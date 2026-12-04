"""Phase 4.1/4.2: notifications (events, API, preferences, email) and deadline reminders."""
import datetime as dt

import pytest
from django.core import mail

from apps.accounts.models import User
from apps.audit.models import ActivityLog
from apps.notifications import reminders
from apps.notifications.models import Notification, ReminderLog
from apps.notifications.services import notify
from apps.notifications.tasks import scan_all_companies, send_notification_email
from apps.tasks.models import Task

from .conftest import add_member, client_for, make_tenant, tenant_url
from .test_eight_d import fill_all

pytestmark = pytest.mark.django_db
S = "company-a"
UTC = dt.timezone.utc


def u(*a, **k):
    return tenant_url(S, *a, **k)


@pytest.fixture
def admin(tenant_a):
    return client_for(tenant_a[0])


@pytest.fixture
def eng(tenant_a):
    return add_member(tenant_a[0].company, "quality_engineer")


def types_for(m):
    return list(Notification.objects.filter(recipient=m).values_list("type", flat=True))


def with_email(m, address="eng@example.com"):
    User.objects.filter(pk=m.user_id).update(email=address)
    m.refresh_from_db()
    m.user.refresh_from_db()
    return m


# --- notify() ----------------------------------------------------------------------------------

def test_notify_skips_actor_foreign_inactive_and_duplicates(tenant_a, tenant_b, eng):
    company, admin_m = tenant_a[0].company, tenant_a[0]
    other = tenant_b[0]
    gone = add_member(company, "viewer")
    gone.status = "inactive"
    gone.save()
    made = notify(company=company, recipients=[admin_m, eng, eng, other, gone, None], type="mentioned", title="Hi",
                  actor=admin_m.user)
    assert [n.recipient_id for n in made] == [eng.id]
    with pytest.raises(ValueError):
        notify(company=company, recipients=[eng], type="nope", title="x")


# --- domain events -----------------------------------------------------------------------------

def test_task_assignment_reassignment_and_completion(tenant_a, admin, eng):
    other = add_member(tenant_a[0].company, "quality_manager")
    r = admin.post(u("tasks"), {"title": "Check gauge", "assignee": str(eng.id), "due_date": "2030-01-01"}, format="json")
    assert r.status_code == 201
    tid = r.json()["id"]
    assert types_for(eng) == ["task_assigned"] and not types_for(tenant_a[0])
    n = Notification.objects.get(recipient=eng)
    assert n.target_type == "task" and str(n.target_id) == tid and n.actor_name

    admin.patch(u("tasks", tid), {"assignee": str(other.id)}, format="json")
    assert types_for(other) == ["task_assigned"] and "task_unassigned" in types_for(eng)

    client_for(other).post(u("tasks", tid, "complete"), {}, format="json")
    assert types_for(tenant_a[0]) == ["task_completed"]  # the creator hears about it


def test_assigning_a_task_to_yourself_is_silent(tenant_a, admin):
    admin.post(u("tasks"), {"title": "Mine", "assignee": str(tenant_a[0].id)}, format="json")
    assert not Notification.objects.exists()


def test_complaint_assignment_notifies_new_owner_and_assignee(tenant_a, admin, eng):
    third = add_member(tenant_a[0].company, "quality_manager")
    r = admin.post(u("complaints", tenant_a[2].id, "assign"), {"owner": str(eng.id), "assignees": [str(third.id)]},
                   format="json")
    assert r.status_code == 200, r.json()
    assert types_for(eng) == ["complaint_assigned"] and types_for(third) == ["complaint_assigned"]


def test_eight_d_approval_events(tenant_a, admin):
    qm = add_member(tenant_a[0].company, "quality_manager")
    rid = admin.post(u("eight-d-reports"), {"complaint": str(tenant_a[2].id)}, format="json").json()["id"]
    fill_all(admin, rid)
    r = admin.post(u("eight-d-reports", rid, "request-approval"), {"approver": str(qm.id)}, format="json")
    assert r.status_code == 200, r.json()
    assert types_for(qm) == ["approval_requested"]
    r = client_for(qm).post(u("eight-d-reports", rid, "decide"),
                            {"decision": "approved", "signed_name": "Quality Manager"}, format="json")
    assert r.status_code == 200, r.json()
    assert types_for(tenant_a[0]) == ["approval_decided"]  # the requester (report creator)
    assert "approved" in Notification.objects.get(recipient=tenant_a[0]).title


def test_comment_mentions(tenant_a, tenant_b, admin, eng):
    body = {"target_type": "complaint", "target_id": str(tenant_a[2].id), "body": "Please look"}
    r = admin.post(u("comments"), {**body, "mentions": [str(eng.id)]}, format="json")
    assert r.status_code == 201, r.json()
    assert types_for(eng) == ["mentioned"]
    assert admin.post(u("comments"), {**body, "mentions": [str(tenant_b[0].id)]}, format="json").status_code == 400
    assert Notification.objects.count() == 1  # nothing leaked to the other company
    assert "mentions" in ActivityLog.objects.filter(action="comment.created").first().changes


# --- API ---------------------------------------------------------------------------------------

def test_notification_api_is_personal(tenant_a, admin, eng):
    admin.post(u("tasks"), {"title": "A", "assignee": str(eng.id)}, format="json")
    admin.post(u("tasks"), {"title": "B", "assignee": str(eng.id)}, format="json")
    c = client_for(eng)
    assert c.get(u("notifications")).json()["count"] == 2
    assert admin.get(u("notifications")).json()["count"] == 0
    assert c.get(u("notifications", action="unread-count")).json() == {"unread": 2}
    first = c.get(u("notifications")).json()["results"][0]
    assert not first["is_read"]
    assert admin.post(u("notifications", first["id"], "read")).status_code == 404  # not theirs
    assert c.post(u("notifications", first["id"], "read")).json()["is_read"]
    assert c.get(u("notifications"), {"unread": "1"}).json()["count"] == 1
    assert c.post(u("notifications", action="read-all")).json() == {"updated": 1}
    assert c.get(u("notifications", action="unread-count")).json() == {"unread": 0}


def test_notifications_require_membership(tenant_a, tenant_b):
    assert client_for(tenant_b[0]).get(u("notifications")).status_code == 404


def test_preferences_default_on_and_can_be_changed(tenant_a, eng):
    c = client_for(eng)
    prefs = c.get(tenant_url(S, "notification-preferences")).json()
    assert all(p["email_enabled"] for p in prefs) and {"task_assigned", "reminder"} <= {p["type"] for p in prefs}
    r = c.put(tenant_url(S, "notification-preferences"),
              {"preferences": [{"type": "task_assigned", "email_enabled": False}]}, format="json")
    assert {p["type"]: p["email_enabled"] for p in r.json()}["task_assigned"] is False
    bad = c.put(tenant_url(S, "notification-preferences"),
                {"preferences": [{"type": "bogus", "email_enabled": False}]}, format="json")
    assert bad.status_code == 400


# --- email -------------------------------------------------------------------------------------

def test_email_is_sent_after_commit_once_and_respects_preferences(tenant_a, admin, eng, django_capture_on_commit_callbacks):
    with_email(eng)
    with django_capture_on_commit_callbacks(execute=True):
        admin.post(u("tasks"), {"title": "Check gauge", "assignee": str(eng.id)}, format="json")
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["eng@example.com"]
    assert "Check gauge" in mail.outbox[0].subject and "/company-a/tasks" in mail.outbox[0].body
    n = Notification.objects.get(recipient=eng)
    assert n.emailed_at is not None
    send_notification_email.delay(str(n.id))  # re-running is a no-op
    assert len(mail.outbox) == 1

    client_for(eng).put(tenant_url(S, "notification-preferences"),
                        {"preferences": [{"type": "task_assigned", "email_enabled": False}]}, format="json")
    with django_capture_on_commit_callbacks(execute=True):
        admin.post(u("tasks"), {"title": "Second", "assignee": str(eng.id)}, format="json")
    assert len(mail.outbox) == 1 and Notification.objects.filter(recipient=eng).count() == 2  # in-app still created


def test_no_email_is_sent_when_the_change_rolls_back(tenant_a, eng, django_capture_on_commit_callbacks):
    from django.db import transaction

    with_email(eng)
    with django_capture_on_commit_callbacks(execute=True):
        try:
            with transaction.atomic():
                notify(company=tenant_a[0].company, recipients=[eng], type="mentioned", title="x")
                raise RuntimeError("rollback")
        except RuntimeError:
            pass
    assert not mail.outbox and not Notification.objects.exists()


# --- reminders ---------------------------------------------------------------------------------

NOON_CHICAGO = dt.datetime(2026, 12, 9, 18, 0, tzinfo=UTC)  # 12:00 in America/Chicago


def make_task(company, assignee, due, **kw):
    return Task.objects.create(company=company, title=kw.pop("title", "T"), assignee=assignee, due_date=due, **kw)


def test_due_soon_reminder_is_sent_once(tenant_a, eng):
    company = tenant_a[0].company
    make_task(company, eng, dt.date(2026, 12, 11))  # due in 2 days (default rule)
    make_task(company, eng, dt.date(2026, 12, 20), title="far away")
    assert reminders.scan_company(company, NOON_CHICAGO) == 1
    n = Notification.objects.get(recipient=eng)
    assert n.type == "reminder" and n.title == "Task due soon: T" and "due in 2 days" in n.body
    assert reminders.scan_company(company, NOON_CHICAGO) == 0  # deduplicated
    assert reminders.scan_company(company, NOON_CHICAGO + dt.timedelta(hours=3)) == 0
    assert ReminderLog.objects.count() == 1


def test_overdue_reminder_repeats_every_n_days(tenant_a, eng, admin):
    company = tenant_a[0].company
    make_task(company, eng, dt.date(2026, 12, 6))  # 3 days late on the 9th
    assert reminders.scan_company(company, NOON_CHICAGO) == 1
    assert reminders.scan_company(company, NOON_CHICAGO) == 0
    assert reminders.scan_company(company, NOON_CHICAGO + dt.timedelta(days=1)) == 1  # default: every 1 day
    admin.patch(u("reminder-rules", "task_overdue"), {"days": 3}, format="json")
    # every 3 days now: period = (days late - 1) // 3, so Dec 11 (5 late) starts period 1 and Dec 12 (6 late) shares it
    assert reminders.scan_company(company, NOON_CHICAGO + dt.timedelta(days=2)) == 1
    assert reminders.scan_company(company, NOON_CHICAGO + dt.timedelta(days=3)) == 0


def test_reminders_skip_finished_disabled_and_early_hours(tenant_a, eng, admin):
    company = tenant_a[0].company
    make_task(company, eng, dt.date(2026, 12, 10), status="done")
    t = make_task(company, eng, dt.date(2026, 12, 10), title="open")
    early = dt.datetime(2026, 12, 9, 10, 0, tzinfo=UTC)  # 04:00 in Chicago
    assert reminders.scan_company(company, early) == 0
    admin.patch(u("reminder-rules", "task_due_soon"), {"enabled": False}, format="json")
    assert reminders.scan_company(company, NOON_CHICAGO) == 0
    admin.patch(u("reminder-rules", "task_due_soon"), {"enabled": True}, format="json")
    assert reminders.scan_company(company, NOON_CHICAGO) == 1
    assert Notification.objects.get().target_id == t.id


def test_today_is_evaluated_in_the_company_time_zone(tenant_a, eng):
    company = tenant_a[0].company  # America/Chicago
    make_task(company, eng, dt.date(2026, 12, 9))
    late_evening = dt.datetime(2026, 12, 10, 1, 0, tzinfo=UTC)  # still Dec 9 (19:00) in Chicago; Dec 10 in UTC
    assert reminders.scan_company(company, late_evening) == 1
    assert Notification.objects.get().title.startswith("Task due soon")  # "due today", not overdue


def test_complaint_and_report_reminders_reach_owner_and_team_leader(tenant_a, eng, admin):
    company, complaint = tenant_a[0].company, tenant_a[2]
    complaint.owner, complaint.due_date = eng, dt.date(2026, 12, 11)
    complaint.save()
    rid = admin.post(u("eight-d-reports"), {"complaint": str(complaint.id), "team_leader": str(eng.id),
                                           "target_close_date": "2026-12-08"}, format="json").json()["id"]
    assert reminders.scan_company(company, NOON_CHICAGO) == 2  # complaint due soon + report overdue
    titles = sorted(Notification.objects.filter(recipient=eng).values_list("title", flat=True))
    assert any(t.startswith("Complaint due soon") for t in titles)
    assert any(t.startswith("8D report overdue") for t in titles)
    assert rid


def test_scan_all_companies_fans_out(tenant_a, tenant_b):
    assert scan_all_companies() == 2


# --- reminder rules API ------------------------------------------------------------------------

def test_reminder_rules_api(tenant_a, admin):
    rules = admin.get(u("reminder-rules")).json()
    assert [r["key"] for r in rules][:2] == ["task_due_soon", "task_overdue"] and len(rules) == 6
    r = admin.patch(u("reminder-rules", "task_due_soon"), {"days": 5, "enabled": False}, format="json")
    assert r.status_code == 200 and r.json()["days"] == 5 and r.json()["enabled"] is False
    assert admin.patch(u("reminder-rules", "task_due_soon"), {"days": 0}, format="json").status_code == 400
    assert admin.patch(u("reminder-rules", "nope"), {"days": 2}, format="json").status_code == 404
    entry = ActivityLog.objects.get(action="reminder_rule.updated")
    assert entry.changes["days"] == {"from": 2, "to": 5}


def test_reminder_rules_need_permission_and_are_isolated(tenant_a, tenant_b, eng):
    assert client_for(eng).get(u("reminder-rules")).status_code == 403
    client_for(tenant_b[0]).patch(tenant_url("company-b", "reminder-rules", "task_due_soon"), {"days": 9}, format="json")
    assert [r for r in client_for(tenant_a[0]).get(u("reminder-rules")).json() if r["key"] == "task_due_soon"][0]["days"] == 2
