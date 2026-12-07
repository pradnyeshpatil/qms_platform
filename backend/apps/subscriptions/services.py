"""Subscription lifecycle. Everything that changes a subscription goes through here so it is always logged."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from . import entitlements
from .models import Plan, Subscription, SubscriptionEvent

S = Subscription.Status
DEFAULT_PLAN_CODE = "standard"


def default_plan() -> Plan:
    plan = Plan.objects.filter(code=DEFAULT_PLAN_CODE).first() or Plan.objects.filter(is_active=True).first()
    if plan is None:
        raise ValidationError({"detail": "No plan is configured."})
    return plan


def _event(sub, type_, actor_name="system", note="", **data):
    return SubscriptionEvent.objects.create(subscription=sub, type=type_, actor_name=actor_name, note=note[:255], data=data)


def _actor(staff):
    return staff.user.full_name or staff.user.email if staff is not None else "system"


def sync_company_status(sub: Subscription) -> None:
    """Keep Company.status in step (a suspended company stays suspended until the platform reactivates it)."""
    company = sub.company
    if company.status in ("suspended", "deleted_pending"):
        return
    wanted = "trial" if sub.status == S.TRIALING else "active"
    if company.status != wanted:
        company.status = wanted
        company.save(update_fields=["status"])


@transaction.atomic
def start_trial(company, *, plan=None) -> Subscription:
    """The subscription created at registration: a trial on the default plan (TRIAL_DAYS, no card)."""
    plan = plan or default_plan()
    now = timezone.now()
    ends = company.trial_ends_at or now + timedelta(days=settings.TRIAL_DAYS)
    sub = Subscription.objects.create(company=company, plan=plan, status=S.TRIALING, started_at=now, trial_ends_at=ends)
    _event(sub, "created", plan=plan.code, trial_ends_at=ends.isoformat())
    return sub


def ensure_subscription(company) -> Subscription:
    return entitlements.subscription_of(company) or start_trial(company)


@transaction.atomic
def change_plan(sub: Subscription, plan: Plan, *, staff=None, note="") -> Subscription:
    if not plan.is_active and plan.pk != sub.plan_id:
        raise ValidationError({"plan": "That plan is no longer available."})
    old, sub.plan = sub.plan, plan
    sub.save(update_fields=["plan", "updated_at"])
    _event(sub, "plan_changed", _actor(staff), note, **{"from": old.code, "to": plan.code})
    return sub


@transaction.atomic
def set_status(sub: Subscription, status: str, *, staff=None, note="", period_end=None) -> Subscription:
    """Manual status change. Activating needs a period end or none (open-ended); cancelling keeps access to period end."""
    if status not in S.values:
        raise ValidationError({"status": "Unknown status."})
    old, now = sub.status, timezone.now()
    sub.status = status
    if status == S.ACTIVE:
        sub.ended_at = None
        if period_end is not None:
            sub.current_period_end = period_end
        elif sub.current_period_end is not None and sub.current_period_end <= now:
            raise ValidationError({"current_period_end": "The period has already ended: give a new end date."})
    elif status == S.EXPIRED:
        sub.ended_at = now
    elif status == S.CANCELLED:
        sub.ended_at = None if sub.current_period_end and sub.current_period_end > now else now
    sub.save()
    _event(sub, "status_changed", _actor(staff), note, **{"from": old, "to": status})
    sync_company_status(sub)
    return sub


@transaction.atomic
def extend_trial(sub: Subscription, *, days: int, staff=None, note="") -> Subscription:
    if not 1 <= days <= 365:
        raise ValidationError({"days": "Use 1 to 365 days."})
    base = max(sub.trial_ends_at or timezone.now(), timezone.now())
    sub.trial_ends_at = base + timedelta(days=days)
    sub.status, sub.ended_at = S.TRIALING, None
    sub.save()
    sub.company.trial_ends_at = sub.trial_ends_at
    sub.company.save(update_fields=["trial_ends_at"])
    _event(sub, "trial_extended", _actor(staff), note, days=days, trial_ends_at=sub.trial_ends_at.isoformat())
    sync_company_status(sub)
    return sub


@transaction.atomic
def update_terms(sub: Subscription, *, staff=None, data: dict) -> Subscription:
    """period end, grace days, overrides, notes, billing reference."""
    changed = {}
    for field in ("current_period_end", "grace_days", "notes", "billing_provider", "external_customer_id"):
        if field in data and getattr(sub, field) != data[field]:
            old = getattr(sub, field)
            setattr(sub, field, data[field])
            changed[field] = {"from": str(old) if old is not None else None, "to": str(data[field]) if data[field] is not None else None}
    if "overrides" in data:
        overrides = data["overrides"] or {}
        bad = set(overrides) - {"limits", "features"}
        if bad:
            raise ValidationError({"overrides": f"Unknown keys: {', '.join(sorted(bad))}."})
        sub.overrides = overrides
        changed["overrides"] = overrides
    if changed:
        sub.save()
        _event(sub, "terms_updated", _actor(staff), **changed)
    return sub


def expire_due() -> int:
    """Daily job: persist "expired" for trials / periods that ran out (enforcement already treats them as expired)."""
    now, count = timezone.now(), 0
    for sub in Subscription.objects.filter(status__in=[S.TRIALING, S.ACTIVE, S.PAST_DUE, S.CANCELLED]).select_related("company", "plan"):
        end = entitlements.access_end(sub)
        if end is not None and now > end:
            with transaction.atomic():
                old, sub.status, sub.ended_at = sub.status, S.EXPIRED, end
                sub.save()
                _event(sub, "expired", "system", **{"from": old})
                sync_company_status(sub)
            count += 1
    return count


def usage(company) -> dict:
    from apps.attachments.services import company_usage_bytes
    from apps.custom_fields.models import CustomFieldDefinition
    from apps.sharing.models import ShareLink

    return {
        "storage_bytes": company_usage_bytes(company),
        "custom_fields": CustomFieldDefinition.objects.for_company(company).filter(is_active=True).count(),
        "share_links": ShareLink.objects.filter(company=company, revoked_at__isnull=True,
                                                expires_at__gt=timezone.now()).count(),
    }
