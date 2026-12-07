"""Plans, subscriptions, entitlements and read-only mode (PROJECT_SPEC §18)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.subscriptions import entitlements, services
from apps.subscriptions.models import Plan, Subscription, SubscriptionEvent
from apps.tenants.models import Company

from .conftest import add_member, client_for, tenant_url
from .platform_helpers import P, platform_client

pytestmark = pytest.mark.django_db
S = "company-a"


def u(*a, **k):
    return tenant_url(S, *a, **k)


def sub_of(tenant):
    return Subscription.objects.get(company=tenant[0].company)


def customer_payload(name="New customer"):
    return {"name": name}


def test_registration_starts_a_trial_on_the_default_plan(api):
    r = api.post("/api/v1/auth/register/", {"company_name": "Acme", "company_slug": "acme", "email": "ann@acme.test",
                                            "password": "Str0ng-Pass-9271", "first_name": "Ann", "last_name": "L"}, format="json")
    assert r.status_code == 201
    sub = Subscription.objects.get(company__slug="acme")
    assert sub.status == "trialing" and sub.plan.code == "standard" and sub.company.status == "trial"
    assert sub.trial_ends_at and sub.events.filter(type="created").exists()
    assert sub.plan.price == 15 and sub.plan.limits["storage_gb"] == 5 and sub.plan.limits["max_file_mb"] == 25


def test_company_admin_sees_plan_limits_and_usage(tenant_a, client_a):
    r = client_a.get(u("subscription"))
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "trialing" and d["effective_status"] == "trialing" and d["read_only_mode"] is False
    assert d["limits"]["max_file_mb"] == 25 and d["features"]["share_links"] is True
    assert set(d["usage"]) == {"storage_bytes", "custom_fields", "share_links"}
    assert "overrides" not in d and "billing_provider" not in d             # staff-only fields stay out
    viewer = client_for(add_member(tenant_a[0].company, "viewer"))
    assert viewer.get(u("subscription")).status_code == 403                 # settings.manage


def test_effective_status_and_grace_then_read_only(tenant_a, client_a):
    sub = sub_of(tenant_a)
    now = timezone.now()
    sub.trial_ends_at = now - timedelta(days=1)
    sub.save()
    assert entitlements.effective_status(sub) == "expired" and not entitlements.is_read_only(tenant_a[0].company)
    assert client_a.post(u("customers"), customer_payload("In grace"), format="json").status_code == 201   # grace: still writable
    sub.refresh_from_db()
    assert client_a.get(u("subscription")).json()["in_grace_period"] is True
    sub.trial_ends_at = now - timedelta(days=8)                              # default grace is 7 days
    sub.save()
    r = client_a.post(u("customers"), customer_payload("Too late"), format="json")
    assert r.status_code == 403 and r.json()["code"] == "subscription_read_only"
    assert client_a.get(u("customers")).status_code == 200                   # reading always works: data is never taken away
    assert client_a.get(u("complaints")).status_code == 200
    assert client_a.patch(u("complaints", tenant_a[2].id), {"title": "x"}, format="json").status_code == 403
    assert client_a.get(u("subscription")).json()["read_only_mode"] is True


def test_expired_workspace_can_still_ask_support_for_help(tenant_a, client_a):
    Subscription.objects.filter(company=tenant_a[0].company).update(trial_ends_at=timezone.now() - timedelta(days=30))
    r = client_a.post(u("support/tickets"), {"subject": "We expired", "description": "Please help renew"}, format="json")
    assert r.status_code == 201


def test_platform_can_restore_an_expired_workspace(tenant_a, client_a):
    Subscription.objects.filter(company=tenant_a[0].company).update(trial_ends_at=timezone.now() - timedelta(days=30))
    assert client_a.post(u("customers"), customer_payload(), format="json").status_code == 403
    _, billing = platform_client("billing")
    sid = sub_of(tenant_a).id
    r = billing.post(P + f"subscriptions/{sid}/extend-trial/", {"days": 14}, format="json")
    assert r.status_code == 200 and r.json()["effective_status"] == "trialing"
    assert client_a.post(u("customers"), customer_payload("Back"), format="json").status_code == 201


def test_active_subscription_without_end_date_never_expires(tenant_a):
    _, billing = platform_client("billing")
    sub = sub_of(tenant_a)
    r = billing.post(P + f"subscriptions/{sub.id}/set-status/", {"status": "active"}, format="json")
    assert r.status_code == 200 and r.json()["effective_status"] == "active"
    sub.refresh_from_db()
    assert sub.company.status == "active" and not entitlements.is_read_only(sub.company, timezone.now() + timedelta(days=3650))


def test_active_with_past_period_end_is_rejected_and_cancelled_keeps_access_until_period_end(tenant_a):
    _, billing = platform_client("billing")
    sub = sub_of(tenant_a)
    past = (timezone.now() - timedelta(days=1)).isoformat()
    r = billing.post(P + f"subscriptions/{sub.id}/set-status/", {"status": "active", "current_period_end": past}, format="json")
    assert r.status_code == 200 and r.json()["effective_status"] == "expired"          # an explicit past end is honoured
    future = (timezone.now() + timedelta(days=10)).isoformat()
    billing.post(P + f"subscriptions/{sub.id}/set-status/", {"status": "active", "current_period_end": future}, format="json")
    r = billing.post(P + f"subscriptions/{sub.id}/set-status/", {"status": "cancelled"}, format="json")
    assert r.json()["status"] == "cancelled" and r.json()["read_only_mode"] is False


def test_change_plan_terms_overrides_and_events(tenant_a):
    _, billing = platform_client("billing")
    _, admin = platform_client("superadmin")
    sub = sub_of(tenant_a)
    plan = admin.post(P + "plans/", {"code": "pro", "name": "Pro", "price": "49.00", "limits": {"storage_gb": 50},
                                     "features": {"custom_fields": True, "share_links": True}}, format="json")
    assert plan.status_code == 201, plan.content
    assert billing.post(P + f"subscriptions/{sub.id}/change-plan/", {"plan": "pro"}, format="json").json()["plan"]["code"] == "pro"
    r = billing.patch(P + f"subscriptions/{sub.id}/terms/", {"overrides": {"limits": {"max_share_links": 1}},
                                                            "grace_days": 30, "billing_provider": "manual"}, format="json")
    assert r.status_code == 200 and r.json()["limits"] == {"storage_gb": 50, "max_share_links": 1} and r.json()["grace_days"] == 30
    assert billing.patch(P + f"subscriptions/{sub.id}/terms/", {"overrides": {"nonsense": 1}}, format="json").status_code == 400
    types = [e["type"] for e in billing.get(P + f"subscriptions/{sub.id}/events/").json()]
    assert {"created", "plan_changed", "terms_updated"} <= set(types)
    assert SubscriptionEvent.objects.filter(subscription=sub, type="plan_changed", actor_name__contains="billing").exists()


def test_inactive_plan_cannot_be_newly_assigned_but_subscribers_keep_it(tenant_a):
    _, admin = platform_client("superadmin")
    plan = Plan.objects.create(code="legacy", name="Legacy", price=5, is_active=False)
    sub = sub_of(tenant_a)
    assert admin.post(P + f"subscriptions/{sub.id}/change-plan/", {"plan": "legacy"}, format="json").status_code == 400
    assert admin.patch(P + f"plans/{Plan.objects.get(code='standard').id}/", {"is_active": False}, format="json").status_code == 200
    sub.refresh_from_db()
    assert sub.plan.code == "standard" and entitlements.get_limit(sub.company, "max_file_mb") == 25   # still works for them


def test_plan_validation_and_no_delete():
    _, admin = platform_client("superadmin")
    base = {"code": "x1", "name": "X", "price": "1.00"}
    assert admin.post(P + "plans/", {**base, "limits": {"storage_gb": -1}}, format="json").status_code == 400
    assert admin.post(P + "plans/", {**base, "features": {"custom_fields": "yes"}}, format="json").status_code == 400
    pid = admin.post(P + "plans/", base, format="json").json()["id"]
    assert admin.delete(P + f"plans/{pid}/").status_code in (403, 405)  # no delete route; fails closed
    assert admin.post(P + "plans/", base, format="json").status_code == 400          # code is unique


def test_plan_features_and_limits_are_enforced(tenant_a, client_a):
    company = tenant_a[0].company
    sub = sub_of(tenant_a)
    body = {"entity_type": "eight_d_report", "key": "po", "label": "PO", "field_type": "text"}
    sub.overrides = {"features": {"custom_fields": False}}
    sub.save()
    r = client_a.post(u("custom-fields"), body, format="json")
    assert r.status_code == 403 and r.json()["code"] == "feature_not_in_plan"
    sub.overrides = {"limits": {"max_custom_fields": 1}}
    sub.save()
    assert client_a.post(u("custom-fields"), body, format="json").status_code == 201
    r = client_a.post(u("custom-fields"), {**body, "key": "po2"}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "plan_limit_reached"
    assert client_a.get(u("custom-fields")).status_code == 200                 # existing data stays readable


def test_share_link_limits_and_feature(tenant_a):
    """The plan gate runs before anything else about the report is looked at."""
    from apps.accounts.models import User
    from apps.sharing import services as share_services
    from apps.subscriptions.exceptions import FeatureNotInPlan, PlanLimitReached

    user = User.objects.get(pk=tenant_a[0].user_id)
    User.objects.filter(pk=user.pk).update(email_verified_at=timezone.now())
    user.refresh_from_db()
    sub = sub_of(tenant_a)
    sub.overrides = {"features": {"share_links": False}}
    sub.save()
    with pytest.raises(FeatureNotInPlan):
        share_services.create_link(company=Company.objects.get(pk=sub.company_id), user=user, report=None)
    sub.overrides = {"limits": {"max_share_links": 0}}
    sub.save()
    with pytest.raises(PlanLimitReached):
        share_services.create_link(company=Company.objects.get(pk=sub.company_id), user=user, report=None)


def test_expire_due_task(tenant_a):
    sub = sub_of(tenant_a)
    sub.trial_ends_at = timezone.now() - timedelta(days=2)
    sub.save()
    from apps.subscriptions.tasks import expire_subscriptions

    assert expire_subscriptions.delay().get() == 1
    sub.refresh_from_db()
    assert sub.status == "expired" and sub.events.filter(type="expired", actor_name="system").exists()
    assert expire_subscriptions.delay().get() == 0                               # idempotent


def test_suspended_company_stays_suspended_when_subscription_changes(tenant_a):
    company = tenant_a[0].company
    Company.objects.filter(pk=company.pk).update(status="suspended")
    sub = sub_of(tenant_a)
    services.set_status(sub, "active")
    company.refresh_from_db()
    assert company.status == "suspended"
