"""Seeds the one default plan (editable afterwards from the platform admin area) and gives every existing company a
subscription, so no company is left without one. Values come from the settings in force at migration time."""
from datetime import timedelta

from django.conf import settings
from django.db import migrations
from django.utils import timezone


def seed(apps, schema_editor):
    Plan, Subscription, Event, Company = (apps.get_model(a, m) for a, m in (
        ("subscriptions", "Plan"), ("subscriptions", "Subscription"), ("subscriptions", "SubscriptionEvent"),
        ("tenants", "Company")))
    plan, _ = Plan.objects.get_or_create(code="standard", defaults={
        "name": "Standard", "description": "Unlimited users, complaints and 8D reports.", "price": "15.00",
        "currency": "USD", "interval": "month",
        "limits": {"storage_gb": settings.ATTACHMENT_COMPANY_QUOTA_BYTES / 1024 ** 3,
                   "max_file_mb": settings.ATTACHMENT_MAX_BYTES / 1024 ** 2,
                   "max_custom_fields": 200, "max_share_links": 500},
        "features": {"custom_fields": True, "share_links": True},
    })
    now = timezone.now()
    for company in Company.objects.filter(subscription__isnull=True):
        trialing = company.status == "trial"
        trial_end = company.trial_ends_at or (now + timedelta(days=settings.TRIAL_DAYS))
        sub = Subscription.objects.create(
            company=company, plan=plan, status="trialing" if trialing else "active", started_at=company.created_at,
            trial_ends_at=trial_end if trialing else None, current_period_end=None,
            notes="Created by the Phase 5 migration." if not trialing else "",
        )
        Event.objects.create(subscription=sub, type="created", actor_name="system", data={"plan": plan.code, "backfill": True})


class Migration(migrations.Migration):
    dependencies = [("subscriptions", "0001_initial"), ("tenants", "0002_company_trial_ends_at_membership_created_at_and_more")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
