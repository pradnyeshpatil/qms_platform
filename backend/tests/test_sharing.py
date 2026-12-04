"""Phase 4.4: customer share links - creation rules, public access, passwords, lockout, expiry, headers, isolation."""
import datetime as dt
import hashlib

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import ActivityLog
from apps.comments.models import Comment
from apps.notifications.models import Notification
from apps.sharing.models import ShareAccessLog, ShareLink
from apps.tenants.models import Company

from .conftest import add_member, client_for, tenant_url
from .test_eight_d import fill_all

pytestmark = pytest.mark.django_db
S = "company-a"
PUB = "/api/v1/public/share/"


def u(*a, **k):
    return tenant_url(S, *a, **k)


@pytest.fixture
def admin(tenant_a):
    User.objects.filter(pk=tenant_a[0].user_id).update(email_verified_at=timezone.now())
    return client_for(tenant_a[0])


@pytest.fixture
def approved(tenant_a, admin):
    """An 8D report with one approved revision."""
    rid = admin.post(u("eight-d-reports"), {"complaint": str(tenant_a[2].id)}, format="json").json()["id"]
    fill_all(admin, rid)
    admin.post(u("eight-d-reports", rid, "request-approval"), {"approver": str(tenant_a[0].id)}, format="json")
    r = admin.post(u("eight-d-reports", rid, "decide"), {"decision": "approved", "signed_name": "Ann Admin"}, format="json")
    assert r.status_code == 200, r.json()
    return rid


def share(c, rid, **body):
    r = c.post(u("share-links"), {"report": rid, **body}, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def pub(api, token, path="", **kw):
    return api.get(f"{PUB}{token}/{path + '/' if path else ''}", **kw)


# --- creating links ----------------------------------------------------------------------------

def test_creating_requires_a_verified_email(tenant_a, approved):
    c = client_for(tenant_a[0])
    User.objects.filter(pk=tenant_a[0].user_id).update(email_verified_at=None)
    r = c.post(u("share-links"), {"report": approved}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "email_not_verified"


def test_token_is_shown_once_and_stored_hashed(tenant_a, admin, approved):
    made = share(admin, approved, recipient_name="Acme QA", recipient_email="qa@acme.test")
    token = made["token"]
    assert len(token) >= 43 and made["url"].endswith(f"/s/{token}") and made["status"] == "active"
    link = ShareLink.objects.get()
    assert link.token_hash == hashlib.sha256(token.encode()).hexdigest() and token not in link.token_hash
    assert link.token_hint == token[:6] and token[6:] not in str(admin.get(u("share-links")).json())
    assert "token" not in admin.get(u("share-links", link.id)).json()
    entry = ActivityLog.objects.get(action="share_link.created")
    assert entry.changes["recipient"] == "qa@acme.test" and token not in str(entry.changes)


def test_validation_rules(tenant_a, tenant_b, admin, approved):
    draft = admin.post(u("eight-d-reports"), {"complaint": str(tenant_a[2].id)}, format="json").json()["id"]
    r = admin.post(u("share-links"), {"report": draft}, format="json")
    assert r.status_code == 400 and "revision" in r.json()["fields"]  # nothing frozen to share yet
    assert admin.post(u("share-links"), {"report": approved, "expires_in_days": 91}, format="json").status_code == 400
    assert admin.post(u("share-links"), {"report": approved, "password": "short"}, format="json").status_code == 400
    other = admin.post(u("eight-d-reports"), {"complaint": str(tenant_a[2].id)}, format="json").json()["id"]
    rev_other = approved  # revision of a different report
    from apps.eight_d_reports.models import ReportRevision

    rev = ReportRevision.objects.get(report_id=rev_other)
    r = admin.post(u("share-links"), {"report": other, "revision": str(rev.id)}, format="json")
    assert r.status_code == 400 and "revision" in r.json()["fields"]


def test_needs_permission_and_other_companies_cannot_touch_links(tenant_a, tenant_b, admin, approved):
    viewer = add_member(tenant_a[0].company, "viewer")
    assert client_for(viewer).post(u("share-links"), {"report": approved}, format="json").status_code == 403
    assert client_for(viewer).get(u("share-links")).status_code == 403
    made = share(admin, approved)
    b = client_for(tenant_b[0])
    User.objects.filter(pk=tenant_b[0].user_id).update(email_verified_at=timezone.now())
    assert b.get(tenant_url("company-b", "share-links")).json()["count"] == 0
    assert b.get(tenant_url("company-b", "share-links", made["id"])).status_code == 404
    assert b.post(tenant_url("company-b", "share-links"), {"report": approved}, format="json").status_code == 400
    assert b.post(tenant_url("company-b", "share-links", made["id"], "revoke")).status_code == 404


# --- public access -----------------------------------------------------------------------------

def test_public_view_without_password(tenant_a, admin, approved, api):
    Comment.objects.create(company=tenant_a[0].company, author=tenant_a[0], target_type="eight_d_report",
                           target_id=approved, body="Visible to customer", visibility="customer_visible")
    Comment.objects.create(company=tenant_a[0].company, author=tenant_a[0], target_type="eight_d_report",
                           target_id=approved, body="Internal only", visibility="internal")
    made = share(admin, approved, recipient_name="Acme QA")
    token = made["token"]

    meta = pub(api, token)
    assert meta.status_code == 200 and meta.json()["requires_password"] is False
    assert meta.json()["company_name"] == "Company company-a" and "report" not in meta.json()

    r = pub(api, token, "report")
    assert r.status_code == 200
    body = r.json()
    assert body["report"]["report"]["number"].startswith("8D-") and body["revision"] == 1
    assert [c["body"] for c in body["comments"]] == ["Visible to customer"]
    flat = str(body["report"])
    assert "'id':" not in flat and "ip_address" not in flat and "_id'" not in flat  # internals stripped
    link = ShareLink.objects.get()
    assert link.view_count == 1 and link.first_viewed_at is not None
    assert Notification.objects.get().type == "share_viewed" and "Acme QA" in Notification.objects.get().title
    pub(api, token, "report")
    assert ShareLink.objects.get().view_count == 2 and Notification.objects.count() == 1  # only the first view pings
    assert admin.get(u("share-links", link.id, "access-log")).json()[0]["outcome"] == "viewed"


def test_public_responses_are_private_and_unindexed(tenant_a, admin, approved, api):
    token = share(admin, approved)["token"]
    for path in ("", "report"):
        r = pub(api, token, path)
        assert r["Cache-Control"] == "no-store" and "noindex" in r["X-Robots-Tag"] and r["Referrer-Policy"] == "no-referrer"
    assert pub(api, "unknown-token")["Cache-Control"] == "no-store"


def test_unknown_token_is_404(api):
    assert pub(api, "x" * 43).status_code == 404 and pub(api, "x" * 43, "report").status_code == 404


def test_password_flow(tenant_a, admin, approved, api):
    token = share(admin, approved, password="Customer-Pass-1")["token"]
    assert pub(api, token).json()["requires_password"] is True
    denied = pub(api, token, "report")
    assert denied.status_code == 401 and denied.json()["code"] == "password_required"
    wrong = api.post(f"{PUB}{token}/unlock/", {"password": "nope"}, format="json")
    assert wrong.status_code == 400
    ok = api.post(f"{PUB}{token}/unlock/", {"password": "Customer-Pass-1"}, format="json")
    access = ok.json()["access"]
    assert pub(api, token, "report", HTTP_X_SHARE_ACCESS=access).status_code == 200
    assert pub(api, token, "report", **{"QUERY_STRING": f"access={access}"}).status_code == 200
    assert pub(api, token, "report", HTTP_X_SHARE_ACCESS="garbage").status_code == 401
    other = share(admin, approved, password="Customer-Pass-1")["token"]  # a token for another link is no good here
    assert pub(api, other, "report", HTTP_X_SHARE_ACCESS=access).status_code == 401
    outcomes = set(ShareAccessLog.objects.values_list("outcome", flat=True))
    assert {"denied", "bad_password", "unlocked", "viewed"} <= outcomes


def test_wrong_passwords_lock_the_link(tenant_a, admin, approved, api, settings):
    token = share(admin, approved, password="Customer-Pass-1")["token"]
    for _ in range(settings.SHARE_PASSWORD_MAX_FAILURES):
        assert api.post(f"{PUB}{token}/unlock/", {"password": "wrong"}, format="json").status_code == 400
    locked = api.post(f"{PUB}{token}/unlock/", {"password": "Customer-Pass-1"}, format="json")  # even the right one
    assert locked.status_code == 429 and locked.json()["code"] == "link_locked"
    ShareAccessLog.objects.filter(outcome="bad_password").update(created_at=timezone.now() - dt.timedelta(hours=1))
    assert api.post(f"{PUB}{token}/unlock/", {"password": "Customer-Pass-1"}, format="json").status_code == 200


def test_expired_revoked_and_suspended_links_are_gone(tenant_a, admin, approved, api):
    made = share(admin, approved)
    token, lid = made["token"], made["id"]
    ShareLink.objects.filter(pk=lid).update(expires_at=timezone.now() - dt.timedelta(minutes=1))
    for path in ("", "report", "pdf"):
        r = pub(api, token, path)
        assert r.status_code == 410 and r.json()["code"] == "link_expired"
    assert admin.get(u("share-links", lid)).json()["status"] == "expired"

    fresh = share(admin, approved)
    r = admin.post(u("share-links", fresh["id"], "revoke"))
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert admin.post(u("share-links", fresh["id"], "revoke")).status_code == 200  # idempotent
    assert ActivityLog.objects.filter(action="share_link.revoked").count() == 1
    gone = pub(api, fresh["token"], "report")
    assert gone.status_code == 410 and gone.json()["code"] == "link_revoked"

    third = share(admin, approved)
    Company.objects.filter(pk=tenant_a[0].company_id).update(status="suspended")
    assert pub(api, third["token"]).status_code == 410


def test_pdf_download_and_switch(tenant_a, admin, approved, api):
    on = share(admin, approved)["token"]
    r = pub(api, on, "pdf")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert "attachment" in r["Content-Disposition"] and r["Cache-Control"] == "no-store"
    assert ShareAccessLog.objects.filter(outcome="pdf").count() == 1
    off = share(admin, approved, allow_download_pdf=False)["token"]
    assert pub(api, off, "pdf").status_code == 403
    assert pub(api, off, "report").status_code == 200  # reading is still allowed


def test_pdf_on_a_password_link_needs_the_access_token(tenant_a, admin, approved, api):
    token = share(admin, approved, password="Customer-Pass-1")["token"]
    assert pub(api, token, "pdf").status_code == 401
    access = api.post(f"{PUB}{token}/unlock/", {"password": "Customer-Pass-1"}, format="json").json()["access"]
    assert pub(api, token, "pdf", HTTP_X_SHARE_ACCESS=access).status_code == 200


def test_unlock_is_throttled(tenant_a, admin, approved, api):
    token = share(admin, approved)["token"]
    codes = [api.post(f"{PUB}{token}/unlock/", {}, format="json").status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and 429 in codes[10:]
