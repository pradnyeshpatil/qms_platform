"""Company management and analytics: metadata only, suspend / activate, everything audited."""
import pytest

from apps.audit.models import ActivityLog
from apps.platform_admin.models import PlatformAuditLog

from .conftest import add_member, client_for, tenant_url
from .platform_helpers import P, platform_client

pytestmark = pytest.mark.django_db


def test_company_list_and_detail_are_metadata_only(tenant_a, tenant_b):
    _, support = platform_client("support_agent")
    r = support.get(P + "companies/")
    assert r.status_code == 200 and r.json()["count"] == 2
    row = next(c for c in r.json()["results"] if c["slug"] == "company-a")
    assert row["plan"] == "standard" and row["subscription_status"] == "trialing" and row["member_count"] == 1
    detail = support.get(P + f"companies/{tenant_a[0].company.id}/").json()
    assert detail["usage"]["complaints"] == 1 and detail["members_by_status"] == {"active": 1}
    assert detail["subscription"]["plan"]["code"] == "standard"
    blob = str(detail) + str(r.json())
    assert "Issue at company-a" not in blob and "Customer of company-a" not in blob and "a@example.com" not in blob.replace(
        detail["contact_email"], "")
    assert support.get(P + "companies/?search=company-b").json()["count"] == 1
    assert support.get(P + "companies/?status=trial").json()["count"] == 2


def test_suspend_blocks_the_tenant_and_activate_restores_it(tenant_a, client_a):
    cid = str(tenant_a[0].company.id)
    _, support = platform_client("support_agent")
    _, admin = platform_client("superadmin")
    assert support.post(P + f"companies/{cid}/suspend/", {"reason": "x" * 20}, format="json").status_code == 403
    assert admin.post(P + f"companies/{cid}/suspend/", {"reason": "short"}, format="json").status_code == 400
    r = admin.post(P + f"companies/{cid}/suspend/", {"reason": "Unpaid invoices after reminders"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    blocked = client_a.get(tenant_url("company-a", "complaints"))
    assert blocked.status_code == 403 and blocked.json()["code"] == "company_inactive"
    assert admin.post(P + f"companies/{cid}/suspend/", {"reason": "Unpaid invoices again"}, format="json").status_code == 400
    r = admin.post(P + f"companies/{cid}/activate/", {"reason": "Paid"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "trial"            # back to what the subscription says
    assert client_a.get(tenant_url("company-a", "complaints")).status_code == 200
    assert admin.post(P + f"companies/{cid}/activate/", format="json").status_code == 400   # not suspended any more
    entry = PlatformAuditLog.objects.get(action="company.suspended")
    assert entry.company_id == tenant_a[0].company.id and entry.changes["reason"].startswith("Unpaid")
    assert ActivityLog.objects.filter(company=tenant_a[0].company, action="company.suspended").exists()  # the customer can see it too


def test_suspended_company_other_tenant_unaffected(tenant_a, tenant_b):
    _, admin = platform_client("superadmin")
    admin.post(P + f"companies/{tenant_a[0].company.id}/suspend/", {"reason": "Terms of service violation"}, format="json")
    assert client_for(tenant_b[0]).get(tenant_url("company-b", "complaints")).status_code == 200


def test_analytics_overview_is_aggregate_only(tenant_a, tenant_b):
    _, analyst = platform_client("read_only_analytics")
    d = analyst.get(P + "analytics/overview/").json()
    assert d["companies"]["total"] == 2 and d["companies"]["by_status"] == {"trial": 2}
    assert d["subscriptions"]["by_status"] == {"trialing": 2} and d["subscriptions"]["monthly_recurring_revenue"] == "0.00"
    assert d["usage"]["complaints"] == 2 and d["usage"]["active_members"] == 2
    assert d["growth"][0]["new_companies"] == 2 and d["support"]["open"] == 0
    _, billing = platform_client("billing")
    sub = tenant_a[0].company.subscription
    billing.post(P + f"subscriptions/{sub.id}/set-status/", {"status": "active"}, format="json")
    assert analyst.get(P + "analytics/overview/").json()["subscriptions"]["monthly_recurring_revenue"] == "15.00"
    assert "Issue at" not in str(d)


def test_audit_log_filters_and_names_the_company(tenant_a):
    _, admin = platform_client("superadmin")
    admin.post(P + f"companies/{tenant_a[0].company.id}/suspend/", {"reason": "Investigating abuse report"}, format="json")
    r = admin.get(P + f"audit-log/?action=company.suspended&company={tenant_a[0].company.id}")
    assert r.status_code == 200 and r.json()["count"] == 1
    assert r.json()["results"][0]["company_name"] == "Company company-a"
    _, support = platform_client("support_agent")
    assert support.get(P + "audit-log/").status_code == 403


def test_tenant_admin_cannot_reach_company_management(tenant_a, client_a):
    assert client_a.get(P + "companies/").status_code == 403
    assert client_a.post(P + f"companies/{tenant_a[0].company.id}/suspend/", {"reason": "x" * 20}, format="json").status_code == 403
