"""Platform-staff realm: two-step sign-in with mandatory TOTP, separate from the tenant login, plus role permissions."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform_admin import totp
from apps.platform_admin.models import PlatformAuditLog, PlatformStaff

from .conftest import PASSWORD, add_member, client_for, tenant_url
from .platform_helpers import P, make_staff, platform_client, sign_in

pytestmark = pytest.mark.django_db


def test_first_sign_in_forces_mfa_enrolment(api):
    staff, _ = make_staff("superadmin", enrolled=False)
    r = api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert r.json() == {"next": "mfa_setup"}
    assert api.get(P + "auth/me/").status_code == 403                    # password alone opens nothing
    secret = api.post(P + "auth/mfa/setup/").json()["secret"]
    assert api.post(P + "auth/mfa/setup/confirm/", {"code": "000000"}, format="json").status_code == 400
    ok = api.post(P + "auth/mfa/setup/confirm/", {"code": totp.code_at(secret, totp.current_step())}, format="json")
    assert ok.status_code == 200 and ok.json()["mfa_enrolled"] is True
    assert api.get(P + "auth/me/").json()["email"] == staff.user.email
    staff.refresh_from_db()
    assert staff.mfa_enrolled and secret not in staff.totp_secret         # stored encrypted, not in the clear


def test_sign_in_with_totp_and_replay_protection(api):
    staff, secret = make_staff("support_agent")
    api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert api.post(P + "auth/mfa/verify/", {"code": "123456"}, format="json").status_code == 400
    code = totp.code_at(secret, totp.current_step())
    assert api.post(P + "auth/mfa/verify/", {"code": code}, format="json").status_code == 200
    assert api.get(P + "auth/me/").status_code == 200
    api.post(P + "auth/logout/")
    assert api.get(P + "auth/me/").status_code == 403
    # the same code can never be used twice, even inside its validity window
    api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert api.post(P + "auth/mfa/verify/", {"code": code}, format="json").status_code == 400
    nxt = totp.code_at(secret, totp.current_step() + 1)
    assert api.post(P + "auth/mfa/verify/", {"code": nxt}, format="json").status_code == 200


def test_bad_password_is_generic_and_locks_after_repeated_failures(api, settings):
    staff, _ = make_staff("superadmin")
    ghost = api.post(P + "auth/login/", {"email": "ghost@x.test", "password": "x"}, format="json")
    assert ghost.status_code == 400 and ghost.json()["message"] == "Invalid credentials."   # same answer as a bad password
    for _ in range(settings.PLATFORM_LOGIN_MAX_FAILURES - 1):
        r = api.post(P + "auth/login/", {"email": staff.user.email, "password": "nope"}, format="json")
        assert r.status_code == 400 and r.json()["message"] == "Invalid credentials."
    # locked by email AND by IP: even the right password is refused until the lock expires
    assert api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json").status_code == 429


def test_deactivated_staff_cannot_sign_in_and_live_session_dies(api):
    staff, secret = make_staff("support_agent")
    c = sign_in(staff, secret)
    admin_staff, admin = platform_client("superadmin")
    assert admin.patch(P + f"staff/{staff.id}/", {"is_active": False}, format="json").status_code == 200
    assert c.get(P + "auth/me/").status_code == 403                      # sessions revoked immediately
    assert api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json").status_code == 400


def test_ip_allowlist(api, settings):
    staff, _ = make_staff("superadmin")
    settings.PLATFORM_IP_ALLOWLIST = ["10.0.0.0/8"]
    r = api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "ip_not_allowed"
    settings.PLATFORM_IP_ALLOWLIST = ["127.0.0.0/8"]
    assert api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json").status_code == 200
    assert PlatformAuditLog.objects.filter(action="staff.login_blocked_ip").exists()


def test_per_staff_ip_allowlist_is_enforced_on_every_request():
    staff, c = platform_client("superadmin")
    assert c.get(P + "auth/me/").status_code == 200
    PlatformStaff.objects.filter(pk=staff.pk).update(allowed_ips=["10.1.2.3"])
    assert c.get(P + "auth/me/").status_code == 403


def test_idle_and_absolute_timeouts():
    staff, c = platform_client("superadmin")
    s = c.session
    s["platform_seen_at"] = (timezone.now() - timedelta(minutes=31)).isoformat()
    s.save()
    r = c.get(P + "auth/me/")
    assert r.status_code == 401 or r.status_code == 403
    staff2, c2 = platform_client("superadmin")
    s = c2.session
    s["platform_login_at"] = (timezone.now() - timedelta(hours=9)).isoformat()
    s.save()
    assert c2.get(P + "auth/me/").status_code in (401, 403)


def test_realms_are_separate(tenant_a):
    staff, c = platform_client("superadmin")
    # a company user's session is no platform session
    tenant_client = client_for(tenant_a[0])
    assert tenant_client.get(P + "companies/").status_code == 403
    # platform staff cannot use the tenant login, and their session has no tenant access
    assert APIClient().post("/api/v1/auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json").status_code == 400
    assert c.get(tenant_url("company-a", "complaints")).status_code == 404
    # nothing is reachable anonymously
    for path in ("companies/", "staff/", "plans/", "subscriptions/", "access-grants/", "support/tickets/",
                 "audit-log/", "analytics/overview/"):
        assert APIClient().get(P + path).status_code == 403, path


def test_role_permissions_are_enforced():
    _, support = platform_client("support_agent")
    _, billing = platform_client("billing")
    _, analyst = platform_client("read_only_analytics")
    assert support.get(P + "companies/").status_code == 200
    assert support.get(P + "staff/").status_code == 403
    assert support.get(P + "analytics/overview/").status_code == 403
    assert support.get(P + "subscriptions/").status_code == 403
    assert billing.get(P + "subscriptions/").status_code == 200
    assert billing.get(P + "support/tickets/").status_code == 403
    assert analyst.get(P + "analytics/overview/").status_code == 200
    assert analyst.post(P + "plans/", {"code": "x", "name": "X", "price": "1"}, format="json").status_code == 403
    assert analyst.get(P + "audit-log/").status_code == 403


def test_staff_management_rules():
    admin_staff, admin = platform_client("superadmin")
    r = admin.post(P + "staff/", {"email": "new@platform.test", "password": PASSWORD, "role": "billing"}, format="json")
    assert r.status_code == 201 and r.json()["mfa_enrolled"] is False
    assert admin.post(P + "staff/", {"email": "new@platform.test", "password": PASSWORD, "role": "billing"}, format="json").status_code == 400
    assert admin.post(P + "staff/", {"email": "weak@platform.test", "password": "123", "role": "billing"}, format="json").status_code == 400
    # the last active superadmin cannot be demoted or deactivated
    assert admin.patch(P + f"staff/{admin_staff.id}/", {"role": "billing"}, format="json").status_code == 400
    assert admin.patch(P + f"staff/{admin_staff.id}/", {"is_active": False}, format="json").status_code == 400
    assert admin.patch(P + f"staff/{admin_staff.id}/", {"allowed_ips": ["not-an-ip"]}, format="json").status_code == 400
    # no self MFA reset; another superadmin can reset it
    assert admin.post(P + f"staff/{admin_staff.id}/reset-mfa/").status_code == 400
    other, other_secret = make_staff("superadmin")
    assert admin.post(P + f"staff/{other.id}/reset-mfa/").status_code == 200
    other.refresh_from_db()
    assert not other.mfa_enrolled
    actions = set(PlatformAuditLog.objects.values_list("action", flat=True))
    assert {"staff.created", "staff.mfa_reset"} <= actions


def test_company_member_email_cannot_become_platform_staff(tenant_a):
    _, admin = platform_client("superadmin")
    r = admin.post(P + "staff/", {"email": "a@example.com", "password": PASSWORD, "role": "support_agent"}, format="json")
    assert r.status_code == 400 and "email" in r.json()["fields"]


def test_platform_audit_log_is_append_only():
    from django.db import connection, transaction

    admin_staff, admin = platform_client("superadmin")
    entry = PlatformAuditLog.objects.first()
    with pytest.raises(RuntimeError):
        entry.save()
    with pytest.raises(RuntimeError):
        PlatformAuditLog.objects.all().update(action="x")
    with pytest.raises(Exception), transaction.atomic(), connection.cursor() as cur:
        cur.execute("UPDATE platform_admin_platformauditlog SET action = 'x'")
    r = admin.get(P + "audit-log/")
    assert r.status_code == 200 and r.json()["count"] >= 1


def test_mfa_switched_off_lets_an_unenrolled_account_in_with_a_password(api, settings):
    settings.PLATFORM_MFA_REQUIRED = False
    staff, _ = make_staff("superadmin", enrolled=False)
    r = api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert r.json() == {"next": "done"}
    assert api.get(P + "auth/me/").json()["email"] == staff.user.email
    assert PlatformAuditLog.objects.filter(action="staff.login").exists()


def test_mfa_switched_off_still_checks_the_password(api, settings):
    settings.PLATFORM_MFA_REQUIRED = False
    staff, _ = make_staff("superadmin", enrolled=False)
    r = api.post(P + "auth/login/", {"email": staff.user.email, "password": "wrong-password"}, format="json")
    assert r.status_code == 400
    assert api.get(P + "auth/me/").status_code == 403


def test_mfa_switched_off_keeps_the_code_step_for_an_enrolled_account(api, settings):
    settings.PLATFORM_MFA_REQUIRED = False
    staff, _ = make_staff("superadmin", enrolled=True)
    r = api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert r.json() == {"next": "mfa_verify"}
    assert api.get(P + "auth/me/").status_code == 403


def test_mfa_required_again_rejects_a_password_only_session(api, settings):
    settings.PLATFORM_MFA_REQUIRED = False
    staff, _ = make_staff("superadmin", enrolled=False)
    api.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert api.get(P + "auth/me/").status_code == 200
    settings.PLATFORM_MFA_REQUIRED = True                                    # switched on before launch
    assert api.get(P + "auth/me/").status_code in (401, 403)
