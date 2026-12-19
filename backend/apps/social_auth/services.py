"""Social sign-in flow: start (signed state), then resolve a verified provider identity to a user.

The flow state is a signed, expiring blob in the `state` parameter (no server session needed). A short-lived cookie binds the flow to the browser that started it.
"""
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers as drf_serializers
from rest_framework.exceptions import ValidationError

from apps.employees import services as employee_services
from apps.tenants.serializers import RegisterSerializer
from apps.tenants.services import register_company

from . import providers
from .models import SocialIdentity

User = get_user_model()
SALT, STATE_MAX_AGE = "social-auth", 600
INTENTS = ("login", "register", "invite")


class SocialError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def start(provider: str, intent: str, extra: dict) -> tuple[str, str]:
    """Returns (authorization url, browser-binding token to set as a cookie)."""
    if not providers.enabled(provider):
        raise SocialError("provider_disabled", "This sign-in method is not available.")
    if intent not in INTENTS:
        raise SocialError("bad_request", "Unknown sign-in intent.")
    keep: dict = {}
    if intent == "invite":
        keep["token"] = extra.get("token", "")
        if not keep["token"]:
            raise SocialError("bad_request", "Missing invitation.")
    if intent == "register":
        name, slug = (extra.get("company_name") or "").strip(), (extra.get("company_slug") or "").strip()
        if not name:
            raise SocialError("bad_request", "Enter your company name first.")
        try:
            slug = RegisterSerializer().validate_company_slug(slug)  # same rules as the register form
        except drf_serializers.ValidationError as e:
            raise SocialError("bad_request", str(e.detail[0]))
        keep |= {"company_name": name[:200], "company_slug": slug}
    bind, nonce, verifier = (secrets.token_urlsafe(24) for _ in range(3))
    state = signing.dumps({"p": provider, "i": intent, "x": keep, "n": nonce, "v": verifier, "b": bind}, salt=SALT)
    return providers.authorization_url(provider, state=state, nonce=nonce, verifier=verifier), bind


def read_state(state: str, provider: str) -> dict:
    try:
        data = signing.loads(state or "", salt=SALT, max_age=STATE_MAX_AGE)
    except signing.BadSignature as e:
        raise SocialError("invalid_state", "This sign-in link expired. Please try again.") from e
    if data.get("p") != provider:
        raise SocialError("invalid_state", "This sign-in link expired. Please try again.")
    return data


def check_binding(provider: str, flow: dict, cookie: str | None) -> None:
    """Login-CSRF defence: the browser finishing the flow must be the one that started it."""
    if not cookie or not secrets.compare_digest(cookie, flow["b"]):
        raise SocialError("invalid_state", "This sign-in link expired. Please try again.")


def error_path(intent: str, flow: dict | None) -> str:
    if intent == "register":
        return "/register"
    if intent == "invite" and flow and flow["x"].get("token"):
        return f"/accept-invite?token={flow['x']['token']}&"
    return "/login"


# --- resolving an identity ---------------------------------------------------------------------------------

def _check_user_allowed(user) -> None:
    if hasattr(user, "platform_staff"):
        raise SocialError("not_allowed", "Platform staff sign in on the staff page.")
    if not user.is_active:
        raise SocialError("account_disabled", "This account is disabled.")


def _link(user, ident: providers.Identity) -> SocialIdentity:
    try:
        link, _ = SocialIdentity.objects.update_or_create(
            user=user, provider=ident.provider, defaults={"subject": ident.subject, "email": ident.email})
    except IntegrityError:
        raise SocialError("account_conflict", "This account is already linked to another user.")
    return link


@transaction.atomic
def resolve(ident: providers.Identity, intent: str, extra: dict):
    """Verified identity -> user (created, linked or found). Raises SocialError with a code the UI can explain."""
    existing = SocialIdentity.objects.select_related("user").filter(provider=ident.provider, subject=ident.subject).first()

    if intent == "invite":
        if not ident.email_verified:
            raise SocialError("email_not_verified", "Your provider has not verified this email address.")
        try:
            membership = employee_services.accept_invitation(
                token=extra["token"], password=None, session_user=None, verified_social_email=ident.email)
        except ValidationError as e:
            raise SocialError("invitation_invalid", _first_message(e))
        user = membership.user
        if existing is not None and existing.user_id != user.pk:
            raise SocialError("account_conflict", "This Google account already belongs to another user.")
        _check_user_allowed(user)
        _link(user, ident)
        return _touch(user, ident)

    if existing is not None:
        if intent == "register":
            raise SocialError("account_exists", "You already have an account. Sign in instead.")
        _check_user_allowed(existing.user)
        return _touch(existing.user, ident)

    if not ident.email or not ident.email_verified:
        raise SocialError("email_not_verified", "Your provider has not verified an email address for this account.")
    user = User.objects.filter(email__iexact=ident.email).first()

    if intent == "register":
        if user is not None:
            raise SocialError("account_exists", "You already have an account. Sign in instead.")
        try:
            membership = register_company(
                company_name=extra["company_name"], slug=extra["company_slug"], email=ident.email, password=None,
                first_name=ident.first_name or ident.email.split("@")[0], last_name=ident.last_name, email_verified=True)
        except ValidationError:
            raise SocialError("slug_taken", "That workspace name was just taken. Choose another.")
        _link(membership.user, ident)
        return _touch(membership.user, ident)

    if user is None:
        raise SocialError("no_account", "No account uses that email. Register your company first, or ask your admin for an invite.")
    _check_user_allowed(user)
    if user.has_usable_password() and user.email_verified_at is None:
        # Pre-hijack defence: someone may have registered this address with a password before its owner showed up.
        user.set_unusable_password()  # also ends every session that account had
    if user.email_verified_at is None:
        user.email_verified_at = timezone.now()
    user.save(update_fields=["password", "email_verified_at"])
    _link(user, ident)
    return _touch(user, ident)


def _touch(user, ident):
    SocialIdentity.objects.filter(provider=ident.provider, subject=ident.subject).update(last_login_at=timezone.now())
    return user


def _first_message(e: ValidationError) -> str:
    d = e.detail
    if isinstance(d, dict):
        d = next(iter(d.values()))
    if isinstance(d, (list, tuple)):
        d = d[0]
    return str(d)
