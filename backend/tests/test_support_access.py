"""SupportAccessGrant (PROJECT_SPEC §16): platform staff see no company data without an explicit, time-limited,
reason-recorded, audited grant that the company can see and revoke."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import ActivityLog
from apps.notifications.models import Notification
from apps.platform_admin.models import PlatformAuditLog, SupportAccessGrant

from .conftest import add_member, client_for, tenant_url
from .platform_helpers import P, platform_client

pytestmark = pytest.mark.django_db
REASON = "Investigating a report that exports fail"


def data(company, what="complaints", pk=None):
    return P + f"company-data/{company.id}/{what}/" + (f"{pk}/" if pk else "")


def request_grant(c, company, **extra):
    return c.post(P + "access-grants/", {"company": str(company.id), "reason": REASON, "duration_hours": 4, **extra}, format="json")


def approve(client, grant_id, slug="company-a", action="approve"):
    return client.post(tenant_url(slug, "support-access", grant_id, action))


def test_no_data_without_a_grant(tenant_a):
    staff, agent = platform_client("support_agent")
    for what in ("complaints", "eight-d-reports"):
        r = agent.get(data(tenant_a[0].company, what))
        assert r.status_code == 403 and r.json()["code"] == "no_active_grant"
    _, superadmin = platform_client("superadmin")
    assert superadmin.get(data(tenant_a[0].company)).status_code == 403          # superadmins get no free pass either


def test_request_approve_read_and_audit_on_both_sides(tenant_a, client_a):
    company = tenant_a[0].company
    staff, agent = platform_client("support_agent")
    r = request_grant(agent, company)
    assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["scope"] == "read_only"
    gid = r.json()["id"]
    assert agent.get(data(company)).status_code == 403                           # pending is not access
    note = Notification.objects.get(type="support_access")
    assert note.recipient == tenant_a[0] and "requested" in note.body              # the company admin is told
    listing = client_a.get(tenant_url("company-a", "support-access")).json()
    assert listing["count"] == 1 and listing["results"][0]["staff_name"] == staff.display_name
    ok = approve(client_a, gid)
    assert ok.status_code == 200 and ok.json()["status"] == "active" and ok.json()["approval_kind"] == "customer"
    assert ok.json()["approved_by_name"]
    rows = agent.get(data(company)).json()
    assert rows["count"] == 1 and rows["results"][0]["title"] == "Issue at company-a"
    detail = agent.get(data(company, pk=tenant_a[2].id)).json()
    assert detail["number"] == tenant_a[2].number and "description" in detail
    # every read leaves a trail the CUSTOMER can read in their own audit log, and the platform keeps its own
    viewed = ActivityLog.objects.filter(company=company, action="support_access.viewed")
    assert viewed.count() == 2 and viewed.filter(target_id=tenant_a[2].id).exists()
    assert viewed.first().changes["staff"] == staff.display_name
    names = {r["action"] for r in client_a.get(tenant_url("company-a", "audit-log")).json()["results"]}
    assert {"support_access.requested", "support_access.approved", "support_access.viewed"} <= names
    assert PlatformAuditLog.objects.filter(action="grant.data_viewed", company=company).count() == 2
    grant = client_a.get(tenant_url("company-a", "support-access", gid)).json()
    assert grant["access_count"] == 2 and grant["last_accessed_at"]


def test_grants_expire_and_cap_the_duration(tenant_a, client_a, settings):
    company = tenant_a[0].company
    _, agent = platform_client("support_agent")
    assert request_grant(agent, company, duration_hours=25).status_code == 400
    assert request_grant(agent, company, duration_hours=0).status_code == 400
    assert request_grant(agent, company, reason="short").status_code == 400
    gid = request_grant(agent, company).json()["id"]
    assert request_grant(agent, company).status_code == 400                      # one live grant at a time
    approve(client_a, gid)
    assert agent.get(data(company)).status_code == 200
    SupportAccessGrant.objects.filter(pk=gid).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert agent.get(data(company)).status_code == 403
    assert client_a.get(tenant_url("company-a", "support-access", gid)).json()["status"] == "expired"
    assert approve(client_a, gid).status_code == 400                             # an expired grant cannot be approved or revoked
    assert approve(client_a, gid, action="revoke").status_code == 400


def test_company_can_revoke_and_deny(tenant_a, client_a):
    company = tenant_a[0].company
    _, agent = platform_client("support_agent")
    gid = request_grant(agent, company).json()["id"]
    approve(client_a, gid)
    assert agent.get(data(company)).status_code == 200
    r = approve(client_a, gid, action="revoke")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert agent.get(data(company)).status_code == 403                           # immediately
    gid2 = request_grant(agent, company).json()["id"]
    assert approve(client_a, gid2, action="deny").json()["status"] == "denied"
    assert agent.get(data(company)).status_code == 403
    assert {"support_access.approved", "support_access.revoked", "support_access.denied"} <= set(
        ActivityLog.objects.filter(company=company).values_list("action", flat=True))


def test_only_company_admins_manage_grants_and_only_their_own(tenant_a, tenant_b, client_a):
    _, agent = platform_client("support_agent")
    gid = request_grant(agent, tenant_a[0].company).json()["id"]
    manager = client_for(add_member(tenant_a[0].company, "quality_manager"))
    assert manager.get(tenant_url("company-a", "support-access")).status_code == 403
    assert approve(manager, gid).status_code == 403
    admin_b = client_for(tenant_b[0])
    assert approve(admin_b, gid, slug="company-b").status_code == 404           # another company's request: not found
    assert admin_b.get(tenant_url("company-b", "support-access")).json()["count"] == 0
    assert approve(admin_b, gid, slug="company-a").status_code == 404           # not a member of company-a at all
    assert SupportAccessGrant.objects.get(pk=gid).status == "pending"


def test_a_grant_for_one_company_does_not_open_another(tenant_a, tenant_b, client_a):
    _, agent = platform_client("support_agent")
    gid = request_grant(agent, tenant_a[0].company).json()["id"]
    approve(client_a, gid)
    assert agent.get(data(tenant_a[0].company)).status_code == 200
    assert agent.get(data(tenant_b[0].company)).status_code == 403
    other_agent_staff, other_agent = platform_client("support_agent")
    assert other_agent.get(data(tenant_a[0].company)).status_code == 403         # grants belong to one person
    # a complaint of company B is not reachable through company A's grant
    assert agent.get(data(tenant_a[0].company, pk=tenant_b[2].id)).status_code == 404


def test_only_roles_that_can_use_grants(tenant_a, client_a):
    company = tenant_a[0].company
    _, billing = platform_client("billing")
    _, analyst = platform_client("read_only_analytics")
    assert request_grant(billing, company).status_code == 403
    assert billing.get(data(company)).status_code == 403
    assert analyst.get(data(company)).status_code == 403


def test_ticket_initiated_requests_are_approved_automatically_but_the_company_is_told(tenant_a, client_a):
    company = tenant_a[0].company
    t = client_a.post(tenant_url("company-a", "support/tickets"), {"subject": "Need help", "description": "d"}, format="json").json()
    from apps.support.models import Ticket

    _, agent = platform_client("support_agent")
    r = request_grant(agent, company, ticket=t["id"])
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["approval_kind"] == "ticket"
    assert r.json()["ticket_number"] == t["number"]
    assert agent.get(data(company)).status_code == 200
    assert "ticket" in Notification.objects.filter(type="support_access").latest("created_at").body
    other = request_grant(agent, company, ticket="00000000-0000-0000-0000-000000000000")
    assert other.status_code == 400


def test_ticket_for_another_company_cannot_be_used_to_skip_approval(tenant_a, tenant_b, client_a):
    t_b = client_for(tenant_b[0]).post(tenant_url("company-b", "support/tickets"), {"subject": "B", "description": "d"}, format="json").json()
    _, agent = platform_client("support_agent")
    assert request_grant(agent, tenant_a[0].company, ticket=t_b["id"]).status_code == 400


def test_company_admin_can_grant_access_for_a_ticket(tenant_a, client_a):
    company = tenant_a[0].company
    t = client_a.post(tenant_url("company-a", "support/tickets"), {"subject": "Need help", "description": "d"}, format="json").json()
    url = tenant_url("company-a", f"support/tickets/{t['id']}", action="grant-access")
    assert client_a.post(url, {"duration_hours": 2}, format="json").status_code == 400          # nobody assigned yet
    staff, agent = platform_client("support_agent")
    agent.post(P + f"support/tickets/{t['id']}/assign/", {"agent": str(staff.id)}, format="json")
    r = client_a.post(url, {"duration_hours": 2}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["ticket_number"] == t["number"]
    assert agent.get(data(company)).status_code == 200
    assert client_a.post(url, {"duration_hours": 2}, format="json").status_code == 400          # already has one
    engineer = client_for(add_member(company, "quality_engineer"))
    assert engineer.post(url, {"duration_hours": 2}, format="json").status_code == 403          # support_access.manage


def test_emergency_access_is_superadmin_only_flagged_and_reviewed_by_someone_else(tenant_a, client_a):
    company = tenant_a[0].company
    support_staff, support = platform_client("support_agent")
    body = {"company": str(company.id), "reason": "Production outage, customer unreachable", "duration_hours": 2}
    assert support.post(P + "access-grants/emergency/", body, format="json").status_code == 403
    boss, superadmin = platform_client("superadmin")
    r = superadmin.post(P + "access-grants/emergency/", body, format="json")
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["emergency"] is True
    assert r.json()["approval_kind"] == "emergency" and r.json()["reviewed_at"] is None
    assert superadmin.get(data(company)).status_code == 200                      # no customer approval needed
    note = Notification.objects.get(type="support_access")
    assert "emergency" in note.title.lower()                                   # but the company is told at once
    assert ActivityLog.objects.filter(company=company, action="support_access.emergency").exists()
    assert superadmin.get(P + "analytics/overview/").json()["pending_emergency_reviews"] == 1
    gid = r.json()["id"]
    assert superadmin.post(P + f"access-grants/{gid}/review/").status_code == 400          # not your own
    reviewer_staff, reviewer = platform_client("superadmin")
    assert reviewer.post(P + f"access-grants/{gid}/review/").json()["reviewed_at"]
    assert reviewer.post(P + f"access-grants/{gid}/review/").status_code == 400            # once
    assert superadmin.get(P + "analytics/overview/").json()["pending_emergency_reviews"] == 0


def test_grant_visibility_and_staff_revocation(tenant_a, client_a):
    company = tenant_a[0].company
    mine_staff, mine = platform_client("support_agent")
    theirs_staff, theirs = platform_client("support_agent")
    _, boss = platform_client("superadmin")
    gid = request_grant(mine, company).json()["id"]
    assert mine.get(P + "access-grants/").json()["count"] == 1
    assert theirs.get(P + "access-grants/").json()["count"] == 0                 # agents only see their own
    assert theirs.get(P + f"access-grants/{gid}/").status_code == 404
    assert theirs.post(P + f"access-grants/{gid}/revoke/").status_code == 404
    assert boss.get(P + "access-grants/").json()["count"] == 1                   # superadmins see all
    assert boss.post(P + f"access-grants/{gid}/revoke/").json()["status"] == "revoked"
    assert PlatformAuditLog.objects.filter(action="grant.revoked", company=company).exists()


def test_granted_eight_d_reports_view(tenant_a, client_a):
    company = tenant_a[0].company
    rid = client_a.post(tenant_url("company-a", "eight-d-reports"), {"complaint": str(tenant_a[2].id)}, format="json").json()["id"]
    _, agent = platform_client("support_agent")
    gid = request_grant(agent, company).json()["id"]
    approve(client_a, gid)
    assert agent.get(data(company, "eight-d-reports")).json()["count"] == 1
    d = agent.get(data(company, "eight-d-reports", rid)).json()
    assert d["complaint_number"] == tenant_a[2].number and [s["code"] for s in d["sections"]][:2] == ["D0", "D1"]
    assert ActivityLog.objects.filter(company=company, action="support_access.viewed", target_type="eight_d_report").exists()


def test_data_endpoints_are_read_only(tenant_a, client_a):
    company = tenant_a[0].company
    _, agent = platform_client("support_agent")
    approve(client_a, request_grant(agent, company).json()["id"])
    assert agent.post(data(company), {"title": "x"}, format="json").status_code in (403, 405)
    assert agent.delete(data(company, pk=tenant_a[2].id)).status_code in (403, 405)
    assert agent.patch(data(company, pk=tenant_a[2].id), {"title": "x"}, format="json").status_code in (403, 405)
