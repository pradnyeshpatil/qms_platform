"""Creating notifications. In-app rows are written in the caller's transaction; email goes out only after commit."""
from django.db import transaction

from apps.core.targets import spec_for, target_label
from apps.tenants.models import Membership

from .catalog import REMINDER_RULES, TYPES
from .models import Notification, NotificationPreference, ReminderRule


def email_enabled(membership, type_: str) -> bool:
    pref = NotificationPreference.objects.filter(membership=membership, type=type_).first()
    return True if pref is None else pref.email_enabled


def notify(*, company, recipients, type, title, body="", target=None, target_type="", target_id=None,
           target_label_="", actor=None) -> list[Notification]:
    """Notify `recipients` (memberships; None entries ignored). Skips the actor, inactive or foreign members, duplicates."""
    if type not in TYPES:
        raise ValueError(f"Unknown notification type: {type}")
    if target is not None:
        spec = spec_for(target)
        target_type, target_id = (spec.key if spec else target_type), target.pk
        target_label_ = target_label_ or target_label(target, spec)
    actor_id = getattr(actor, "pk", None)
    actor_name = (actor.full_name or actor.email or "") if actor is not None else ""
    seen, created = set(), []
    for m in recipients:
        if m is None or m.pk in seen:
            continue
        seen.add(m.pk)
        if m.company_id != company.id or m.status != Membership.Status.ACTIVE or (actor_id and m.user_id == actor_id):
            continue
        n = Notification.objects.create(
            company=company, recipient=m, type=type, title=title[:255], body=body, target_type=target_type,
            target_id=target_id, target_label=target_label_[:255], actor_name=actor_name,
        )
        created.append(n)
        if m.user.email and email_enabled(m, type):
            from .tasks import send_notification_email

            transaction.on_commit(lambda nid=str(n.id): send_notification_email.delay(nid))
    return created


# --- reminder rules ----------------------------------------------------------------------------

def rules_for(company) -> list[ReminderRule]:
    """All rules for the company, creating any missing ones from the catalog defaults."""
    have = {r.key: r for r in ReminderRule.objects.filter(company=company)}
    for key, spec in REMINDER_RULES.items():
        if key not in have:
            have[key], _ = ReminderRule.objects.get_or_create(company=company, key=key, defaults={"days": spec["days"]})
    return [have[k] for k in REMINDER_RULES]


def membership_of(company, user):
    """The user's active membership in `company` (None if they have none), e.g. to notify a record's creator."""
    if user is None:
        return None
    return Membership.objects.filter(company=company, user=user, status=Membership.Status.ACTIVE).select_related("user").first()
