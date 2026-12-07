"""Helpers for platform-admin tests: staff accounts that are already MFA-enrolled, and a client signed in through the
real two-step flow."""
import itertools

from rest_framework.test import APIClient

from apps.platform_admin import crypto, services, totp
from apps.platform_admin.models import PlatformStaff

from .conftest import PASSWORD

P = "/api/v1/platform/"
_counter = itertools.count(1)


def make_staff(role="superadmin", *, enrolled=True, email=None, **extra) -> tuple[PlatformStaff, str]:
    """(staff, totp_secret). Created through the service, like the management command does."""
    n = next(_counter)
    staff = services.create_staff(actor=None, email=email or f"{role.replace('_', '-')}{n}@platform.test", password=PASSWORD,
                                  role=role, first_name="Pat", last_name=role, **extra)
    secret = totp.new_secret()
    if enrolled:
        from django.utils import timezone

        staff.totp_secret, staff.mfa_enrolled_at = crypto.encrypt(secret), timezone.now()
        staff.save(update_fields=["totp_secret", "mfa_enrolled_at"])
    return staff, secret


def sign_in(staff, secret, *, step_offset=0) -> APIClient:
    c = APIClient()
    r = c.post(P + "auth/login/", {"email": staff.user.email, "password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.json()["next"] == "mfa_verify", r.content
    code = totp.code_at(secret, totp.current_step() + step_offset)
    r = c.post(P + "auth/mfa/verify/", {"code": code}, format="json")
    assert r.status_code == 200, r.content
    return c


def platform_client(role="superadmin", **extra):
    staff, secret = make_staff(role, **extra)
    return staff, sign_in(staff, secret)
