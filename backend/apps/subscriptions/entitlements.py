"""The one place that answers "what may this company do?" (PROJECT_SPEC §18). Feature code asks here and never reads
prices or limits from settings. Companies without a subscription row (should not happen after Phase 5) are
unrestricted so a data gap can never lock customers out."""
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from .exceptions import FeatureNotInPlan, PlanLimitReached
from .models import Subscription

READ_ONLY_STATUSES = ("expired", "cancelled")


def subscription_of(company) -> Subscription | None:
    try:
        return company.subscription  # cached when the caller select_related("company__subscription")
    except ObjectDoesNotExist:
        return None


def access_end(sub: Subscription):
    """The instant paid/trial access stops (None = never)."""
    if sub.status == Subscription.Status.TRIALING:
        return sub.trial_ends_at
    if sub.status in (Subscription.Status.ACTIVE, Subscription.Status.PAST_DUE):
        return sub.current_period_end
    if sub.status == Subscription.Status.CANCELLED:
        return sub.current_period_end or sub.ended_at or sub.updated_at
    return sub.ended_at or sub.current_period_end or sub.trial_ends_at or sub.updated_at  # expired


def grace_days(sub: Subscription) -> int:
    return settings.SUBSCRIPTION_GRACE_DAYS if sub.grace_days is None else sub.grace_days


def effective_status(sub: Subscription, now=None) -> str:
    """The stored status, except that a trial / period that has run out is "expired" even before the daily job
    persists it (so enforcement never depends on Celery Beat being up)."""
    now = now or timezone.now()
    if sub.status in (Subscription.Status.EXPIRED,):
        return sub.status
    end = access_end(sub)
    if end is not None and now > end:
        return Subscription.Status.EXPIRED
    return sub.status


def is_read_only(company, now=None) -> bool:
    """Read-only once the end of access plus the grace period has passed. Data is never deleted."""
    sub = subscription_of(company)
    if sub is None:
        return False
    now = now or timezone.now()
    if effective_status(sub, now) != Subscription.Status.EXPIRED:
        return False
    end = access_end(sub)
    return end is None or now > end + timedelta(days=grace_days(sub))


def in_grace(company, now=None) -> bool:
    sub = subscription_of(company)
    now = now or timezone.now()
    return bool(sub) and effective_status(sub, now) == "expired" and not is_read_only(company, now)


def _merged(sub: Subscription, bucket: str) -> dict:
    return {**(getattr(sub.plan, bucket) or {}), **((sub.overrides or {}).get(bucket) or {})}


def limits_of(company) -> dict:
    sub = subscription_of(company)
    return _merged(sub, "limits") if sub else {}


def features_of(company) -> dict:
    sub = subscription_of(company)
    return _merged(sub, "features") if sub else {}


def get_limit(company, key: str, default=None):
    """The numeric limit for `key`, or `default` when the plan sets none (None = unlimited)."""
    value = limits_of(company).get(key)
    return default if value is None else value


def has_feature(company, key: str) -> bool:
    sub = subscription_of(company)
    if sub is None:
        return True
    return bool(features_of(company).get(key, False))


def require_feature(company, key: str, label: str = "") -> None:
    if not has_feature(company, key):
        raise FeatureNotInPlan(f"{label or key.replace('_', ' ').capitalize()} is not included in your plan.")


def check_count_limit(company, key: str, current: int, *, label: str, adding: int = 1) -> None:
    limit = get_limit(company, key)
    if limit is not None and current + adding > limit:
        raise PlanLimitReached(f"Your plan allows at most {limit} {label}.")


def storage_limit_bytes(company) -> int:
    gb = get_limit(company, "storage_gb")
    return int(gb * 1024 ** 3) if gb is not None else settings.ATTACHMENT_COMPANY_QUOTA_BYTES


def max_file_bytes(company) -> int:
    mb = get_limit(company, "max_file_mb")
    return int(mb * 1024 ** 2) if mb is not None else settings.ATTACHMENT_MAX_BYTES
