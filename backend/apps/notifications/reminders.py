"""Deadline reminder scan (PROJECT_SPEC §12). Idempotent: a `ReminderLog` row is claimed before each send, so
running the scan twice (or concurrently) never reminds the same person about the same thing in the same window."""
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.complaints.models import Complaint, ComplaintStatus
from apps.eight_d_reports.models import EightDReport
from apps.tasks.models import Task

from .catalog import REMINDER_RULES
from .models import ReminderLog
from .services import notify, rules_for

log = logging.getLogger(__name__)


def local_now(company, now=None):
    try:
        tz = ZoneInfo(company.timezone)
    except Exception:  # unknown zone name: fall back rather than fail the whole scan
        tz = ZoneInfo("UTC")
    return (now or timezone.now()).astimezone(tz)


def _candidates(company, kind, mode, days, today):
    """(target, due_date, recipients) for open records inside the rule's date window."""
    if mode == "due_soon":
        window = {"__gte": today, "__lte": today + timedelta(days=days)}
    else:
        window = {"__lt": today}
    if kind == "task":
        field = "due_date"
        qs = Task.objects.for_company(company).exclude(status__in=Task.FINISHED).select_related("assignee__user")
        who = lambda t: [t.assignee]  # noqa: E731
    elif kind == "complaint":
        field = "due_date"
        qs = (Complaint.objects.for_company(company).exclude(status__category__in=ComplaintStatus.FINISHED)
              .select_related("owner__user").prefetch_related("assignees__membership__user"))
        who = lambda c: [c.owner, *[a.membership for a in c.assignees.all()]]  # noqa: E731
    else:
        field = "target_close_date"
        qs = (EightDReport.objects.for_company(company).exclude(status__in=("submitted", "closed"))
              .select_related("team_leader__user"))
        who = lambda r: [r.team_leader]  # noqa: E731
    qs = qs.filter(**{f"{field}{k}": v for k, v in window.items()})
    for obj in qs:
        yield obj, getattr(obj, field), who(obj)


def _title(kind, obj):
    label = {"task": "Task", "complaint": "Complaint", "eight_d": "8D report"}[kind]
    name = obj.title if kind == "task" else obj.number
    return label, name


def scan_company(company, now=None) -> int:
    """Send every reminder that is due for `company` right now. Returns how many were sent."""
    local = local_now(company, now)
    if local.hour < settings.REMINDER_HOUR_LOCAL:
        return 0
    today, sent = local.date(), 0
    for rule in rules_for(company):
        spec = REMINDER_RULES[rule.key]
        if not rule.enabled:
            continue
        days = max(rule.days, 1)
        for obj, due, recipients in _candidates(company, spec["kind"], spec["mode"], days, today):
            if spec["mode"] == "due_soon":
                window, delta = "due", (due - today).days
                when = "is due today" if delta == 0 else f"is due in {delta} day{'s' if delta != 1 else ''}"
                head = "due soon"
            else:
                late = (today - due).days
                window, head = f"overdue-{(late - 1) // days}", "overdue"
                when = f"is {late} day{'s' if late != 1 else ''} overdue"
            target_type = "eight_d_report" if spec["kind"] == "eight_d" else spec["kind"]
            label, name = _title(spec["kind"], obj)
            for m in {r.pk: r for r in recipients if r is not None}.values():
                with transaction.atomic():
                    _, claimed = ReminderLog.objects.get_or_create(
                        company=company, rule_key=rule.key, target_type=target_type, target_id=obj.pk,
                        recipient=m, window=window)
                    if not claimed:
                        continue
                    notify(company=company, recipients=[m], type="reminder", title=f"{label} {head}: {name}",
                           body=f"{label} {name} {when} (due {due.isoformat()}).", target=obj)
                    sent += 1
    return sent
