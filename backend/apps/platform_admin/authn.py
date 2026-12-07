"""Platform-staff sign-in (separate route and realm) and the DRF authentication / permission classes for platform routes.

Sign-in is two steps and Django's `login()` only happens after the second factor succeeds:
  (When PLATFORM_MFA_REQUIRED is off, an account that never enrolled is logged in straight after step 1.)
  1. password  -> server remembers "pending staff" in the session, answers which MFA step is next
  2. TOTP code (or first-time enrolment + code) -> session is logged in and flagged as a platform session
The platform flag, an idle timeout, an absolute timeout and the IP allowlist are re-checked on every request.
"""
import ipaddress
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, PermissionDenied, Throttled, ValidationError
from rest_framework.permissions import BasePermission

from . import audit, catalog, crypto, totp
from .models import PlatformStaff

SESSION_KEY = "platform_staff_id"
PENDING_KEY = "platform_pending"
PENDING_SECRET_KEY = "platform_pending_secret"
LOGIN_AT, SEEN_AT = "platform_login_at", "platform_seen_at"
PENDING_MINUTES = 10
ANY_STAFF = "__any_staff__"


# --- IP allowlist -------------------------------------------------------------------------------------------

def _matches(ip: str, rules) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for rule in rules:
        try:
            if addr in ipaddress.ip_network(str(rule).strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


def ip_allowed(staff: PlatformStaff, ip: str | None) -> bool:
    for rules in (settings.PLATFORM_IP_ALLOWLIST, staff.allowed_ips):
        if rules and not (ip and _matches(ip, rules)):
            return False
    return True


def _ip(request) -> str | None:
    return request.META.get("REMOTE_ADDR") or None


# --- failure counters (cache) ------------------------------------------------------------------------------

def _fail_key(kind, ident):
    return f"platform-fail:{kind}:{str(ident).lower()}"


def _check_locked(*keys):
    if any(cache.get(k, 0) >= settings.PLATFORM_LOGIN_MAX_FAILURES for k in keys):
        raise Throttled(detail="Too many failed attempts. Try again later.")


def _record_failure(*keys):
    for k in keys:
        try:
            cache.incr(k)
        except ValueError:
            cache.set(k, 1, settings.PLATFORM_LOGIN_LOCK_MINUTES * 60)


# --- sign-in steps -----------------------------------------------------------------------------------------

def begin_login(request, email: str, password: str) -> dict:
    ip = _ip(request)
    keys = (_fail_key("email", email or ""), _fail_key("ip", ip or "-"))
    _check_locked(*keys)
    User = get_user_model()
    user = User.objects.filter(email__iexact=(email or "").strip()).select_related("platform_staff").first()
    staff = getattr(user, "platform_staff", None) if user else None
    ok = bool(user and user.check_password(password or "") and user.is_active and staff and staff.is_active)
    if user is None:
        User().set_password(password or "")  # equalise timing
    if not ok:
        _record_failure(*keys)
        audit.log(action="staff.login_failed", changes={"email": (email or "")[:120]}, actor_name="")
        raise ValidationError({"detail": "Invalid credentials."})
    if not ip_allowed(staff, ip):
        audit.log(staff=staff, action="staff.login_blocked_ip", changes={"ip": ip})
        raise PermissionDenied({"detail": "Sign-in is not allowed from this network.", "code": "ip_not_allowed"})
    if not staff.mfa_enrolled and not settings.PLATFORM_MFA_REQUIRED:
        _complete_login(request, staff)  # password only: MFA is switched off and this account never enrolled
        return {"next": "done"}
    request.session[PENDING_KEY] = {"staff": str(staff.id), "at": timezone.now().isoformat()}
    request.session.pop(PENDING_SECRET_KEY, None)
    return {"next": "mfa_verify" if staff.mfa_enrolled else "mfa_setup"}


def pending_staff(request) -> PlatformStaff:
    pending = request.session.get(PENDING_KEY)
    if pending:
        try:
            fresh = timezone.now() - datetime.fromisoformat(pending["at"]) <= timedelta(minutes=PENDING_MINUTES)
        except (KeyError, ValueError):
            fresh = False
        staff = PlatformStaff.objects.select_related("user").filter(pk=pending["staff"], is_active=True).first() if fresh else None
        if staff is not None:
            return staff
    request.session.pop(PENDING_KEY, None)
    raise NotAuthenticated("Sign in with your password first.")


def setup_start(request) -> dict:
    staff = pending_staff(request)
    if staff.mfa_enrolled:
        raise ValidationError({"detail": "MFA is already set up. Enter your authenticator code."})
    secret = totp.new_secret()
    request.session[PENDING_SECRET_KEY] = secret
    return {"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, staff.user.email)}


def setup_confirm(request, code: str) -> PlatformStaff:
    staff = pending_staff(request)
    keys = (_fail_key("staff", staff.id),)
    _check_locked(*keys)
    secret = request.session.get(PENDING_SECRET_KEY)
    if staff.mfa_enrolled or not secret:
        raise ValidationError({"detail": "Start MFA setup first."})
    step = totp.verify(secret, code)
    if step is None:
        _record_failure(*keys)
        raise ValidationError({"code": "That code is not valid."})
    staff.totp_secret, staff.mfa_enrolled_at, staff.last_totp_step = crypto.encrypt(secret), timezone.now(), step
    staff.save(update_fields=["totp_secret", "mfa_enrolled_at", "last_totp_step"])
    audit.log(staff=staff, action="staff.mfa_enrolled")
    return _complete_login(request, staff)


def mfa_verify(request, code: str) -> PlatformStaff:
    staff = pending_staff(request)
    keys = (_fail_key("staff", staff.id),)
    _check_locked(*keys)
    secret = crypto.decrypt(staff.totp_secret) if staff.mfa_enrolled else None
    if secret is None:
        raise ValidationError({"detail": "MFA is not set up for this account."})
    step = totp.verify(secret, code, last_step=staff.last_totp_step)
    # conditional update: two concurrent requests cannot both spend the same code
    if step is None or not PlatformStaff.objects.filter(pk=staff.pk, last_totp_step__lt=step).update(last_totp_step=step):
        _record_failure(*keys)
        audit.log(staff=staff, action="staff.mfa_failed")
        raise ValidationError({"code": "That code is not valid."})
    cache.delete(keys[0])
    return _complete_login(request, staff)


def _complete_login(request, staff: PlatformStaff) -> PlatformStaff:
    login(request, staff.user, backend="apps.accounts.backends.EmailBackend")  # cycles the session key
    now = timezone.now().isoformat()
    request.session[SESSION_KEY], request.session[LOGIN_AT], request.session[SEEN_AT] = str(staff.id), now, now
    audit.log(staff=staff, action="staff.login")
    return staff


def sign_out(request) -> None:
    staff_id = request.session.get(SESSION_KEY)
    if staff_id:
        audit.log(action="staff.logout", actor_name="", changes={"staff_id": staff_id})
    logout(request)


# --- DRF classes -------------------------------------------------------------------------------------------

class PlatformSessionAuthentication(SessionAuthentication):
    """A logged-in session that completed the platform sign-in. Tenant sessions are never accepted here."""

    def authenticate(self, request):
        django_request = request._request
        user = getattr(django_request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        session = django_request.session
        staff_id = session.get(SESSION_KEY)
        if not staff_id:
            return None
        staff = PlatformStaff.objects.select_related("user").filter(pk=staff_id, user=user, is_active=True).first()
        now = timezone.now()
        if staff is None or not user.is_active or (settings.PLATFORM_MFA_REQUIRED and not staff.mfa_enrolled):
            raise AuthenticationFailed("Platform session is no longer valid.")
        try:
            seen = datetime.fromisoformat(session[SEEN_AT])
            started = datetime.fromisoformat(session[LOGIN_AT])
        except (KeyError, ValueError):
            raise AuthenticationFailed("Platform session is no longer valid.")
        if now - seen > timedelta(minutes=settings.PLATFORM_SESSION_IDLE_MINUTES) or \
                now - started > timedelta(hours=settings.PLATFORM_SESSION_ABSOLUTE_HOURS):
            logout(django_request)
            raise AuthenticationFailed({"detail": "Session expired. Sign in again.", "code": "session_expired"})
        if not ip_allowed(staff, _ip(django_request)):
            raise PermissionDenied({"detail": "Not allowed from this network.", "code": "ip_not_allowed"})
        self.enforce_csrf(request)
        session[SEEN_AT] = now.isoformat()
        return (user, staff)


def resolve_permission(view, request):
    mapping = getattr(view, "platform_permission_map", None)
    if mapping is not None:
        return mapping.get(getattr(view, "action", None) or request.method.lower())
    return getattr(view, "platform_permission", None)


class HasPlatformPermission(BasePermission):
    """The staff member's role must grant the permission the view declares (fail closed when it declares none)."""

    def has_permission(self, request, view):
        staff = request.auth if isinstance(request.auth, PlatformStaff) else None
        if staff is None:
            return False
        permission = resolve_permission(view, request)
        if permission is None:
            raise PermissionDenied("This endpoint declares no platform permission.")
        if permission != ANY_STAFF and not catalog.can(staff.role, permission):
            raise PermissionDenied("Your platform role does not allow this action.")
        request.staff = staff
        return True


class PlatformViewMixin:
    authentication_classes = [PlatformSessionAuthentication]
    permission_classes = [HasPlatformPermission]
