"""Google sign-in: the flow, the account-linking rules, and ID-token verification. Only the network is faked."""
import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core import signing
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.social_auth import providers, services
from apps.social_auth.models import SocialIdentity
from apps.tenants.models import Company, Invitation, Membership

from .conftest import PASSWORD, make_tenant, role_of
from .platform_helpers import make_staff

pytestmark = pytest.mark.django_db

BASE = "/api/v1/auth/social/"
FRONTEND = "http://localhost:5173"


@pytest.fixture(autouse=True)
def _providers(settings):
    settings.FRONTEND_URL = FRONTEND
    settings.SOCIAL_REDIRECT_BASE = FRONTEND
    settings.GOOGLE_OAUTH_CLIENT_ID, settings.GOOGLE_OAUTH_CLIENT_SECRET = "g-client", "g-secret"


def ident(email="ann@acme.test", *, provider="google", sub="sub-1", verified=True, first="Ann", last="Lee"):
    return providers.Identity(provider=provider, subject=sub, email=email, email_verified=verified,
                              first_name=first, last_name=last)


def begin(api, provider="google", **params):
    r = api.get(f"{BASE}{provider}/start/", params or {"intent": "login"})
    assert r.status_code == 200, r.content
    return parse_qs(urlparse(r.json()["url"]).query)["state"][0], r.json()["url"]


def finish(api, state, identity, provider="google", *, method="get", extra=None):
    """Complete the flow as the provider would, with `identity` as the verified result."""
    data = {"code": "auth-code", "state": state, **(extra or {})}
    with mock.patch.object(providers, "fetch_identity", return_value=identity) as fetch:
        r = api.get(f"{BASE}{provider}/callback/", data) if method == "get" else api.post(f"{BASE}{provider}/callback/", data)
    assert r.status_code == 302, r.content
    return r, fetch


def location(r):
    u = urlparse(r["Location"])
    return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}


def signed_in(api):
    return api.get("/api/v1/auth/me/").status_code == 200


def run(api, identity, **params):
    state, _ = begin(api, **params)
    return finish(api, state, identity)[0]


# --- availability --------------------------------------------------------------------------------------------

def test_providers_endpoint_lists_only_configured_providers(api):
    assert api.get(BASE + "providers/").json() == {"google": True}


def test_unconfigured_provider_cannot_start_or_finish(api, settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = ""
    assert api.get(BASE + "google/start/", {"intent": "login"}).status_code == 400
    assert api.get(BASE + "nope/start/", {"intent": "login"}).status_code == 400
    r = api.get(BASE + "google/callback/", {"code": "x", "state": "y"})
    assert location(r)[1]["social_error"] == "provider_disabled"


def test_authorization_url_carries_pkce_nonce_and_state(api):
    state, url = begin(api, intent="login")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.google.com/") and q["client_id"] == "g-client"
    assert q["redirect_uri"] == f"{FRONTEND}/api/v1/auth/social/google/callback/"
    assert q["code_challenge_method"] == "S256" and q["nonce"] and q["scope"] == "openid email profile"
    flow = signing.loads(state, salt="social-auth")
    assert providers.pkce_challenge(flow["v"]) == q["code_challenge"] and flow["n"] == q["nonce"]


# --- sign-in -------------------------------------------------------------------------------------------------

def test_signs_in_an_existing_user_by_verified_email_and_links_the_identity(api, tenant_a):
    r = run(api, ident("a@example.com"), intent="login")
    assert location(r)[0] == "/" and r["Cache-Control"] == "no-store"
    assert signed_in(api) and api.get("/api/v1/auth/me/").json()["email"] == "a@example.com"
    link = SocialIdentity.objects.get()
    assert (link.provider, link.subject, link.user.email) == ("google", "sub-1", "a@example.com")
    assert tenant_a[0].user.has_usable_password()                      # a normal account keeps its password


def test_second_sign_in_matches_on_subject_even_if_the_email_changed(api, tenant_a):
    run(api, ident("a@example.com"), intent="login")
    other = APIClient()
    r = run(other, ident("renamed@elsewhere.test"), intent="login")
    assert location(r)[0] == "/" and other.get("/api/v1/auth/me/").json()["email"] == "a@example.com"


def test_unknown_email_gets_no_account_and_no_session(api):
    r = run(api, ident("nobody@x.test"), intent="login")
    assert location(r) == ("/login", {"social_error": "no_account"})
    assert not signed_in(api) and not User.objects.filter(email="nobody@x.test").exists()


def test_unverified_provider_email_is_never_trusted(api, tenant_a):
    r = run(api, ident("a@example.com", verified=False), intent="login")
    assert location(r)[1]["social_error"] == "email_not_verified"
    assert not signed_in(api) and not SocialIdentity.objects.exists()


def test_platform_staff_cannot_use_social_sign_in(api):
    staff, _ = make_staff("superadmin", enrolled=True)
    r = run(api, ident(staff.user.email), intent="login")
    assert location(r)[1]["social_error"] == "not_allowed" and not signed_in(api)


def test_disabled_account_is_refused(api, tenant_a):
    User.objects.filter(pk=tenant_a[0].user_id).update(is_active=False)
    r = run(api, ident("a@example.com"), intent="login")
    assert location(r)[1]["social_error"] == "account_disabled" and not signed_in(api)


def test_pre_hijacked_unverified_account_loses_its_password_when_the_real_owner_signs_in(api, tenant_a):
    user = tenant_a[0].user
    User.objects.filter(pk=user.pk).update(email_verified_at=None)      # registered with a password, never verified
    attacker = APIClient()
    assert attacker.post("/api/v1/auth/login/", {"email": "a@example.com", "password": PASSWORD}, format="json").status_code == 200
    run(api, ident("a@example.com"), intent="login")                    # the real owner arrives via Google
    user.refresh_from_db()
    assert not user.has_usable_password() and user.email_verified
    assert attacker.post("/api/v1/auth/login/", {"email": "a@example.com", "password": PASSWORD}, format="json").status_code == 400
    assert attacker.get("/api/v1/auth/me/").status_code in (401, 403)   # the attacker's live session died too


# --- sign-up -------------------------------------------------------------------------------------------------

def test_register_creates_a_company_and_a_passwordless_admin(api):
    r = run(api, ident("owner@newco.test"), intent="register", company_name="NewCo", company_slug="newco")
    assert location(r)[0] == "/" and signed_in(api)
    user = User.objects.get(email="owner@newco.test")
    assert not user.has_usable_password() and user.email_verified and user.first_name == "Ann"
    m = Membership.objects.get(user=user)
    assert m.company.slug == "newco" and m.role.system_key == "company_admin" and m.status == "active"
    assert m.company.subscription.status == "trialing"                  # same trial as the register form
    assert SocialIdentity.objects.get(user=user).subject == "sub-1"


def test_register_refuses_an_email_that_already_has_an_account(api, tenant_a):
    r = run(api, ident("a@example.com"), intent="register", company_name="Dup", company_slug="dup-co")
    assert location(r) == ("/register", {"social_error": "account_exists"})
    assert not Company.objects.filter(slug="dup-co").exists() and not signed_in(api)


def test_register_validates_the_workspace_name_before_leaving_the_site(api, tenant_a):
    for params in ({"company_name": "X", "company_slug": "company-a"}, {"company_name": "X", "company_slug": "Bad Slug!"},
                   {"company_name": "", "company_slug": "fine-slug"}):
        assert api.get(BASE + "google/start/", {"intent": "register", **params}).status_code == 400


def test_register_failing_late_leaves_nothing_behind(api):
    state, _ = begin(api, intent="register", company_name="Race", company_slug="race-co")
    make_tenant("race-co", "someone@else.test")                         # the slug is taken while the user is at Google
    r, _ = finish(api, state, ident("owner@race.test"))
    assert location(r)[1]["social_error"] == "slug_taken"
    assert not User.objects.filter(email="owner@race.test").exists() and not SocialIdentity.objects.exists()


# --- invitations ---------------------------------------------------------------------------------------------

@pytest.fixture
def invited(tenant_a, settings, django_capture_on_commit_callbacks):
    settings.DEBUG = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    admin = APIClient()
    admin.force_login(tenant_a[0].user)
    from .conftest import tenant_url
    r = admin.post(tenant_url("company-a", "employees", action="invite"), {
        "email": "new@hire.test", "first_name": "New", "last_name": "Hire", "role": str(role_of(tenant_a[0].company, "viewer").id),
    }, format="json")
    assert r.status_code == 201, r.content
    return r.json()["dev_invite_url"].split("token=")[1]


def test_invitee_can_accept_with_google_without_choosing_a_password(api, invited):
    r = run(api, ident("new@hire.test", sub="new-sub"), intent="invite", token=invited)
    assert location(r)[0] == "/" and signed_in(api)
    user = User.objects.get(email="new@hire.test")
    assert not user.has_usable_password() and user.email_verified
    assert Membership.objects.get(user=user).status == "active" and Invitation.objects.get().accepted_at


def test_invitation_needs_the_invited_address(api, invited):
    r = run(api, ident("someone-else@x.test", sub="s2"), intent="invite", token=invited)
    path, q = location(r)
    assert path == "/accept-invite" and q["social_error"] == "invitation_invalid" and q["token"] == invited
    assert Membership.objects.get(user__email="new@hire.test").status == "invited" and not signed_in(api)


def test_invite_intent_requires_a_token_and_a_verified_email(api, invited):
    assert api.get(BASE + "google/start/", {"intent": "invite"}).status_code == 400
    r = run(api, ident("new@hire.test", verified=False), intent="invite", token=invited)
    assert location(r)[1]["social_error"] == "email_not_verified"
    assert Membership.objects.get(user__email="new@hire.test").status == "invited"


# --- state, binding and the callback ---------------------------------------------------------------------------

def test_tampered_and_expired_state_is_rejected(api, tenant_a):
    state, _ = begin(api, intent="login")
    r = api.get(BASE + "google/callback/", {"code": "c", "state": state[:-3] + "xyz"})
    assert location(r) == ("/login", {"social_error": "invalid_state"})
    with mock.patch.object(services, "STATE_MAX_AGE", -1):
        r = api.get(BASE + "google/callback/", {"code": "c", "state": state})
    assert location(r)[1]["social_error"] == "invalid_state" and not signed_in(api)


def test_unknown_provider_is_refused(api):
    state, _ = begin(api, intent="login")
    r = api.get(BASE + "apple/callback/", {"code": "c", "state": state})
    assert location(r)[1]["social_error"] == "provider_disabled"
    assert api.get(BASE + "apple/start/", {"intent": "login"}).status_code == 400


def test_login_csrf_flow_started_in_another_browser_is_rejected(api, tenant_a):
    state, _ = begin(api, intent="login")                              # the attacker's browser began this flow
    victim = APIClient()
    with mock.patch.object(providers, "fetch_identity", return_value=ident("a@example.com")) as fetch:
        r = victim.get(BASE + "google/callback/", {"code": "c", "state": state})
    assert location(r)[1]["social_error"] == "invalid_state" and not signed_in(victim) and not fetch.called
    victim.cookies["social_bind"] = "guess"
    with mock.patch.object(providers, "fetch_identity", return_value=ident("a@example.com")):
        r = victim.get(BASE + "google/callback/", {"code": "c", "state": state})
    assert location(r)[1]["social_error"] == "invalid_state"


def test_user_cancelling_at_the_provider_comes_back_cleanly(api):
    state, _ = begin(api, intent="register", company_name="NewCo", company_slug="newco")
    r = api.get(BASE + "google/callback/", {"error": "access_denied", "state": state})
    assert location(r) == ("/register", {"social_error": "cancelled"})


def test_provider_failure_is_reported_not_raised(api, tenant_a):
    state, _ = begin(api, intent="login")
    with mock.patch.object(providers, "_post_form", side_effect=OSError("boom")):
        r = api.get(BASE + "google/callback/", {"code": "c", "state": state})
    assert location(r)[1]["social_error"] == "provider_error" and not signed_in(api)


def test_binding_cookie_is_cleared_after_the_callback(api, tenant_a):
    state, _ = begin(api, intent="login")
    r, _ = finish(api, state, ident("a@example.com"))
    assert r.cookies["social_bind"]["max-age"] == 0 or r.cookies["social_bind"].value == ""


# --- identity claims -----------------------------------------------------------------------------------------

def test_email_verified_claim_is_understood():
    assert providers.identity_from_claims("google", {"sub": "1", "email": "A@B.test", "email_verified": True}).email == "a@b.test"
    assert not providers.identity_from_claims("google", {"sub": "1", "email": "a@b.test", "email_verified": False}).email_verified


# --- ID-token verification (the security core, with real signatures) --------------------------------------------

@pytest.fixture
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk_of(key, kid="k1"):
    d = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return {**d, "kid": kid, "alg": "RS256", "use": "sig"}


def make_token(key, *, kid="k1", **over):
    now = int(time.time())
    claims = {"iss": "https://accounts.google.com", "aud": "g-client", "sub": "u1", "iat": now, "exp": now + 600,
              "nonce": "N", "email": "a@b.test", "email_verified": True} | over
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256", headers={"kid": kid})


def verify(token, keys, nonce="N"):
    with mock.patch.object(providers, "_http_json", return_value={"keys": keys}):
        return providers.verify_id_token("google", token, nonce)


def test_a_good_token_verifies(rsa_key):
    assert verify(make_token(rsa_key), [jwk_of(rsa_key)])["sub"] == "u1"


@pytest.mark.parametrize("over", [
    {"aud": "someone-elses-client"}, {"iss": "https://evil.example"}, {"exp": int(time.time()) - 5},
    {"nonce": "other"}, {"nonce": None}, {"sub": None},
])
def test_bad_claims_are_rejected(rsa_key, over):
    with pytest.raises(providers.ProviderError) as e:
        verify(make_token(rsa_key, **over), [jwk_of(rsa_key)])
    assert e.value.code == "invalid_token"


def test_a_token_signed_with_a_different_key_is_rejected(rsa_key):
    forged = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(providers.ProviderError):
        verify(make_token(forged), [jwk_of(rsa_key)])


def test_unknown_key_id_and_alg_none_are_rejected(rsa_key):
    with pytest.raises(providers.ProviderError):
        verify(make_token(rsa_key, kid="rotated-away"), [jwk_of(rsa_key)])
    now = int(time.time())
    unsigned = jwt.encode({"iss": "https://accounts.google.com", "aud": "g-client", "sub": "u1", "iat": now, "exp": now + 60, "nonce": "N"},
                          None, algorithm="none", headers={"kid": "k1"})
    with pytest.raises(providers.ProviderError):
        verify(unsigned, [jwk_of(rsa_key)])


def test_rotated_provider_keys_are_refetched_once(rsa_key):
    from django.core.cache import cache
    cache.set("social-jwks:google", [jwk_of(rsa.generate_private_key(public_exponent=65537, key_size=2048), kid="old")], 3600)
    with mock.patch.object(providers, "_http_json", return_value={"keys": [jwk_of(rsa_key, kid="new")]}) as fetch:
        claims = providers.verify_id_token("google", make_token(rsa_key, kid="new"), "N")
    assert claims["sub"] == "u1" and fetch.call_count == 1


def test_full_exchange_uses_the_pkce_verifier_and_verifies_the_token(api, rsa_key, tenant_a):
    state, _ = begin(api, intent="login")
    flow = signing.loads(state, salt="social-auth")
    token = make_token(rsa_key, nonce=flow["n"], email="a@example.com")
    sent = {}

    def post(url, data):
        sent.update(data)
        return {"id_token": token}

    with mock.patch.object(providers, "_post_form", side_effect=post), \
            mock.patch.object(providers, "_http_json", return_value={"keys": [jwk_of(rsa_key)]}):
        r = api.get(BASE + "google/callback/", {"code": "the-code", "state": state})
    assert location(r)[0] == "/" and signed_in(api)
    assert sent["code"] == "the-code" and sent["code_verifier"] == flow["v"] and sent["client_secret"] == "g-secret"
    assert sent["redirect_uri"] == f"{FRONTEND}/api/v1/auth/social/google/callback/"
