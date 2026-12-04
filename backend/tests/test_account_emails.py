"""Phase 4.3: email verification and self-service password reset."""
import re

import pytest
from django.core import mail
from django.core import signing
from rest_framework.test import APIClient

from apps.accounts.models import User

from .conftest import PASSWORD, client_for

pytestmark = pytest.mark.django_db
A = "/api/v1/auth/"


def link_param(name):
    return re.search(rf"{name}=([^\s&]+)", mail.outbox[-1].body).group(1)


def test_me_reports_verification_and_verification_flow(tenant_a):
    user, c = tenant_a[0].user, client_for(tenant_a[0])
    assert c.get(A + "me/").json()["email_verified"] is False
    assert c.post(A + "send-verification/").json() == {"sent": True}
    assert mail.outbox[-1].to == [user.email]
    token = link_param("token")
    anon = APIClient()
    assert anon.post(A + "verify-email/", {"token": token}, format="json").json() == {"verified": True}
    assert c.get(A + "me/").json()["email_verified"] is True
    assert c.post(A + "send-verification/").json() == {"sent": False}  # already verified: nothing to send


def test_verification_rejects_garbage_changed_email_and_expired_links(tenant_a, settings):
    user = tenant_a[0].user
    anon = APIClient()
    assert anon.post(A + "verify-email/", {"token": "nope"}, format="json").status_code == 400
    stale = signing.dumps({"u": str(user.pk), "e": "old@example.com"}, salt="accounts.email-verify")
    assert anon.post(A + "verify-email/", {"token": stale}, format="json").status_code == 400  # address changed since
    settings.EMAIL_VERIFICATION_TTL_HOURS = 0
    fresh = signing.dumps({"u": str(user.pk), "e": user.email}, salt="accounts.email-verify")
    assert anon.post(A + "verify-email/", {"token": fresh}, format="json").status_code == 400
    user.refresh_from_db()
    assert user.email_verified_at is None


def test_accepting_an_invitation_verifies_the_new_users_address(tenant_a, admin_client=None):
    from apps.employees import services as emp
    from apps.rbac.models import Role

    company, admin = tenant_a[0].company, tenant_a[0]
    role = Role.objects.get(company=company, system_key="viewer")
    m, token = emp.invite_employee(company=company, invited_by=admin.user, email="new@example.com", first_name="N",
                                   last_name="U", role=role)
    emp.accept_invitation(token=token, password="An0ther-Str0ng-Pass-77", session_user=None)
    assert User.objects.get(email="new@example.com").email_verified


def test_password_reset_flow_is_single_use_and_revokes_sessions(tenant_a):
    user = tenant_a[0].user
    c = client_for(tenant_a[0])
    assert c.get(A + "me/").status_code == 200
    anon = APIClient()
    r = anon.post(A + "password-reset/", {"email": user.email.upper()}, format="json")
    assert r.status_code == 200 and len(mail.outbox) == 1
    uid, token = link_param("uid"), link_param("token")
    new = "Brand-New-Pass-48213"
    assert anon.post(A + "password-reset/confirm/", {"uid": uid, "token": token, "new_password": "123"},
                     format="json").status_code == 400  # weak password, token still good
    ok = anon.post(A + "password-reset/confirm/", {"uid": uid, "token": token, "new_password": new}, format="json")
    assert ok.status_code == 200
    assert anon.post(A + "login/", {"email": user.email, "password": new}, format="json").status_code == 200
    assert APIClient().post(A + "login/", {"email": user.email, "password": PASSWORD}, format="json").status_code == 400
    assert c.get(A + "me/").status_code in (401, 403)  # old session gone
    again = anon.post(A + "password-reset/confirm/", {"uid": uid, "token": token, "new_password": "Another-Pass-99231"},
                      format="json")
    assert again.status_code == 400  # the link only works once


def test_password_reset_does_not_reveal_whether_the_address_exists(tenant_a):
    anon = APIClient()
    known = anon.post(A + "password-reset/", {"email": tenant_a[0].user.email}, format="json")
    unknown = anon.post(A + "password-reset/", {"email": "nobody@example.com"}, format="json")
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    assert len(mail.outbox) == 1  # only the real account got mail


def test_password_reset_rejects_bad_tokens(tenant_a):
    anon = APIClient()
    body = {"uid": "bogus", "token": "x-y", "new_password": "Brand-New-Pass-48213"}
    assert anon.post(A + "password-reset/confirm/", body, format="json").status_code == 400


def test_password_reset_is_throttled(tenant_a):
    anon = APIClient()
    codes = [anon.post(A + "password-reset/", {"email": "x@example.com"}, format="json").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]
