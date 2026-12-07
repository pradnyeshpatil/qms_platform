"""Support portal: customer side (tenant API) and agent side (platform API). Internal notes never reach customers."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.notifications.models import Notification
from apps.platform_admin.models import PlatformAuditLog
from apps.support.models import Ticket, TicketAttachment

from .conftest import add_member, client_for, tenant_url
from .platform_helpers import P, platform_client

pytestmark = pytest.mark.django_db
S = "company-a"
PDF = b"%PDF-1.7\n%test\n"


def u(*a, **k):
    return tenant_url(S, "support/tickets", *a, **k)


def pdf(name="shot.pdf"):
    return SimpleUploadedFile(name, PDF, content_type="application/pdf")


def open_ticket(c, **extra):
    r = c.post(u(), {"subject": "Export fails", "description": "The CSV export spins forever.", **extra}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def test_create_list_detail_and_numbering(tenant_a, client_a):
    t = open_ticket(client_a)
    assert t["number"].startswith("TCK-") and t["number"].endswith("-00001") and t["status"] == "open"
    assert open_ticket(client_a)["number"].endswith("-00002")
    assert [m["body"] for m in t["messages"]] == ["The CSV export spins forever."]
    listing = client_a.get(u()).json()
    assert listing["count"] == 2 and "messages" not in listing["results"][0]
    assert client_a.get(u(t["id"])).json()["created_by_name"]
    assert client_a.get(u() + "?search=Export&status=open").json()["count"] == 2


def test_ticket_requires_permission_and_is_company_scoped(tenant_a, tenant_b, client_a):
    t = open_ticket(client_a)
    viewer = client_for(add_member(tenant_a[0].company, "viewer"))
    assert viewer.get(u()).status_code == 403 and viewer.post(u(), {"subject": "x", "description": "y"}, format="json").status_code == 403
    other = client_for(tenant_b[0])
    assert other.get(tenant_url("company-b", "support/tickets", t["id"])).status_code == 404
    assert other.get(tenant_url("company-b", "support/tickets")).json()["count"] == 0
    assert other.get(u()).status_code == 404                                   # not a member of company-a
    engineer = client_for(add_member(tenant_a[0].company, "quality_engineer"))
    assert engineer.get(u(t["id"])).status_code == 200                         # support.create sees the company's tickets


def test_validation(tenant_a, client_a):
    assert client_a.post(u(), {"subject": "", "description": "x"}, format="json").status_code == 400
    assert client_a.post(u(), {"subject": "x", "description": "y", "priority": "asap"}, format="json").status_code == 400
    assert client_a.post(u(), {"subject": "x", "description": "y", "related_target_type": "complaint"}, format="json").status_code == 400


def test_related_record_must_be_visible_and_grants_no_access(tenant_a, tenant_b, client_a):
    t = open_ticket(client_a, related_target_type="complaint", related_target_id=str(tenant_a[2].id))
    assert t["related_label"] == tenant_a[2].number and t["related_target_type"] == "complaint"
    foreign = client_a.post(u(), {"subject": "x", "description": "y", "related_target_type": "complaint",
                                  "related_target_id": str(tenant_b[2].id)}, format="json")
    assert foreign.status_code == 404                                           # another company's record: no existence leak
    _, agent = platform_client("support_agent")
    assert agent.get(P + f"company-data/{tenant_a[0].company.id}/complaints/{tenant_a[2].id}/").status_code == 403  # pointer != access


def test_internal_notes_never_reach_the_customer(tenant_a, client_a):
    t = open_ticket(client_a)
    staff, agent = platform_client("support_agent")
    note = agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "INTERNAL: customer is on the old build", "visibility": "internal"},
                      format="json")
    assert note.status_code == 201 and note.json()["visibility"] == "internal"
    agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "Please update to the latest version."}, format="json")
    mine = client_a.get(u(t["id"])).json()
    bodies = [m["body"] for m in mine["messages"]]
    assert "Please update to the latest version." in bodies and not any("INTERNAL" in b for b in bodies)
    assert all("visibility" not in m for m in mine["messages"])
    assert "INTERNAL" not in client_a.get(u()).content.decode()
    theirs = agent.get(P + f"support/tickets/{t['id']}/").json()
    assert [m["visibility"] for m in theirs["messages"]] == ["public", "internal", "public"]
    assert theirs["company_name"] == "Company company-a"


def test_internal_note_does_not_change_status_or_notify(tenant_a, client_a):
    t = open_ticket(client_a)
    _, agent = platform_client("support_agent")
    agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "note to self", "visibility": "internal"}, format="json")
    assert Ticket.objects.get(pk=t["id"]).status == "open"
    assert not Notification.objects.filter(type="support_reply").exists()


def test_status_flow_and_notification(tenant_a, client_a):
    t = open_ticket(client_a)
    staff, agent = platform_client("support_agent")
    agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "Looking into it."}, format="json")
    ticket = Ticket.objects.get(pk=t["id"])
    assert ticket.status == "waiting_customer" and ticket.assigned_agent_id == staff.id    # replying claims an unassigned ticket
    n = Notification.objects.get(type="support_reply")
    assert n.recipient == tenant_a[0] and t["number"] in n.title and n.target_type == "support_ticket"
    client_a.post(u(t["id"], action="reply"), {"body": "Here is more detail."}, format="json")
    assert Ticket.objects.get(pk=t["id"]).status == "waiting_support"
    agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "Fixed.", "status": "resolved"}, format="json")
    assert Ticket.objects.get(pk=t["id"]).status == "resolved" and Ticket.objects.get(pk=t["id"]).resolved_at
    client_a.post(u(t["id"], action="reply"), {"body": "Still broken, sorry."}, format="json")   # a customer reply reopens it
    ticket = Ticket.objects.get(pk=t["id"])
    assert ticket.status == "waiting_support" and ticket.resolved_at is None
    assert client_a.post(u(t["id"], action="close")).json()["status"] == "closed"
    assert client_a.post(u(t["id"], action="reply"), {"body": "hello?"}, format="json").status_code == 400
    assert agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "hello?"}, format="json").status_code == 400


def test_agent_actions_assign_priority_status_escalate_and_audit(tenant_a, client_a):
    t = open_ticket(client_a)
    me, agent = platform_client("support_agent")
    other, _ = platform_client("support_agent")
    billing_staff, _ = platform_client("billing")
    url = P + f"support/tickets/{t['id']}/"
    assert agent.post(url + "assign/", {"agent": str(other.id)}, format="json").json()["assigned_agent_name"]
    assert Ticket.objects.get(pk=t["id"]).status == "in_progress"
    assert agent.post(url + "assign/", {"agent": str(billing_staff.id)}, format="json").status_code == 400    # only support agents
    assert agent.post(url + "assign/", {"agent": None}, format="json").json()["assigned_agent"] is None
    assert agent.post(url + "set-priority/", {"priority": "high"}, format="json").json()["priority"] == "high"
    assert agent.post(url + "set-priority/", {"priority": "meh"}, format="json").status_code == 400
    assert agent.post(url + "set-status/", {"status": "waiting_support"}, format="json").json()["status"] == "waiting_support"
    esc = agent.post(url + "escalate/", {"reason": "Customer is down"}, format="json").json()
    assert esc["priority"] == "urgent" and esc["escalated_at"]
    assert agent.post(url + "set-status/", {"status": "closed"}, format="json").json()["closed_at"]
    actions = set(PlatformAuditLog.objects.filter(target_label=t["number"]).values_list("action", flat=True))
    assert {"ticket.assigned", "ticket.priority_changed", "ticket.status_changed", "ticket.escalated"} <= actions
    assert client_a.get(u(t["id"])).json()["priority"] == "urgent"


def test_platform_ticket_list_filters_and_roles(tenant_a, tenant_b, client_a):
    open_ticket(client_a)
    other = client_for(tenant_b[0])
    other.post(tenant_url("company-b", "support/tickets"), {"subject": "B problem", "description": "z"}, format="json")
    me, agent = platform_client("support_agent")
    assert agent.get(P + "support/tickets/").json()["count"] == 2
    assert agent.get(P + f"support/tickets/?company={tenant_b[0].company.id}").json()["count"] == 1
    assert agent.get(P + "support/tickets/?unassigned=1").json()["count"] == 2
    assert agent.get(P + "support/tickets/?mine=1").json()["count"] == 0
    assert agent.get(P + "support/tickets/?search=B problem").json()["count"] == 1
    _, analyst = platform_client("read_only_analytics")
    assert analyst.get(P + "support/tickets/").status_code == 403
    assert client_a.get(P + "support/tickets/").status_code == 403


def test_attachments_validated_downloadable_and_internal_ones_hidden(tenant_a, client_a):
    r = client_a.post(u(), {"subject": "Screenshot", "description": "See file", "files": [pdf("one.pdf"), pdf("two.pdf")]},
                      format="multipart")
    assert r.status_code == 201, r.content
    t = r.json()
    att = t["messages"][0]["attachments"]
    assert [a["original_name"] for a in att] == ["one.pdf", "two.pdf"]
    got = client_a.get(u(t["id"], action=f"attachments/{att[0]['id']}"))
    assert got.status_code == 200 and b"".join(got.streaming_content) == PDF
    assert got["X-Content-Type-Options"] == "nosniff" and "attachment" in got["Content-Disposition"]
    bad = client_a.post(u(), {"subject": "x", "description": "y", "files": SimpleUploadedFile("x.exe", b"MZ")}, format="multipart")
    assert bad.status_code == 400 and not Ticket.objects.filter(subject="x").exists()      # rolled back with the ticket
    fake = client_a.post(u(), {"subject": "x2", "description": "y", "files": SimpleUploadedFile("a.pdf", b"not a pdf")}, format="multipart")
    assert fake.status_code == 400
    _, agent = platform_client("support_agent")
    internal = agent.post(P + f"support/tickets/{t['id']}/reply/", {"body": "log", "visibility": "internal", "files": pdf("log.pdf")},
                          format="multipart").json()
    iid = internal["attachments"][0]["id"]
    assert agent.get(P + f"support/tickets/{t['id']}/attachments/{iid}/").status_code == 200
    assert client_a.get(u(t["id"], action=f"attachments/{iid}")).status_code == 404       # internal attachment: not for customers
    assert TicketAttachment.objects.count() == 3
    too_many = client_a.post(u(t["id"], action="reply"), {"body": "b", "files": [pdf(f"{i}.pdf") for i in range(6)]}, format="multipart")
    assert too_many.status_code == 400


def test_attachment_download_is_company_scoped(tenant_a, tenant_b, client_a):
    t = client_a.post(u(), {"subject": "S", "description": "d", "files": pdf()}, format="multipart").json()
    aid = t["messages"][0]["attachments"][0]["id"]
    other = client_for(tenant_b[0])
    assert other.get(tenant_url("company-b", f"support/tickets/{t['id']}/attachments/{aid}")).status_code == 404


def test_file_size_follows_the_plan(tenant_a, client_a):
    sub = tenant_a[0].company.subscription
    sub.overrides = {"limits": {"max_file_mb": 0.00001}}                        # ~10 bytes
    sub.save()
    r = client_a.post(u(), {"subject": "big", "description": "d", "files": pdf()}, format="multipart")
    assert r.status_code == 400


def test_ticket_actions_are_in_the_company_audit_trail(tenant_a, client_a):
    from apps.audit.models import ActivityLog

    t = open_ticket(client_a)
    client_a.post(u(t["id"], action="close"))
    actions = set(ActivityLog.objects.filter(company=tenant_a[0].company, target_id=t["id"]).values_list("action", flat=True))
    assert actions == {"ticket.created", "ticket.closed"}
