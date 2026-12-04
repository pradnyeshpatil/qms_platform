from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core import signing
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework.exceptions import ValidationError


def revoke_user_sessions(user) -> int:
    """Delete every live session of `user` (Django DB sessions carry no user column, so decode).

    Fine at MVP scale; move to a session-key index on a Session subclass if volume grows.
    """
    uid = str(user.pk)
    n = 0
    for s in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if s.get_decoded().get("_auth_user_id") == uid:
            s.delete()
            n += 1
    return n


def change_password(user, *, current_password: str, new_password: str) -> None:
    if not user.check_password(current_password):
        raise ValidationError({"current_password": "Current password is incorrect."})
    if current_password == new_password:
        raise ValidationError({"new_password": "Choose a password different from the current one."})
    try:
        validate_password(new_password, user)
    except Exception as e:  # django ValidationError -> DRF
        raise ValidationError({"new_password": list(getattr(e, "messages", [str(e)]))})
    user.set_password(new_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])


# --- email verification (needed before external sharing) -------------------------------------------

VERIFY_SALT = "accounts.email-verify"


def _frontend(path: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/{path}"


def send_verification_email(user) -> bool:
    """Email a signed, expiring link. No-op (False) when there is no address or it is already verified."""
    if not user.email or user.email_verified:
        return False
    token = signing.dumps({"u": str(user.pk), "e": user.email}, salt=VERIFY_SALT)
    send_mail(
        subject="Verify your email address",
        message=(f"Hello {user.first_name or ''},\n\nConfirm that {user.email} is yours so you can share reports with "
                 f"customers:\n{_frontend('verify-email?token=' + token)}\n\n"
                 f"The link works for {settings.EMAIL_VERIFICATION_TTL_HOURS} hours."),
        from_email=None, recipient_list=[user.email],
    )
    return True


def verify_email(token: str):
    """Mark the address in `token` as verified. A changed address or an old link is rejected."""
    from .models import User

    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=settings.EMAIL_VERIFICATION_TTL_HOURS * 3600)
        user = User.objects.get(pk=data["u"], is_active=True)
    except (signing.BadSignature, User.DoesNotExist, KeyError, ValueError):
        raise ValidationError({"detail": "This verification link is invalid or has expired."})
    if user.email != data["e"]:
        raise ValidationError({"detail": "This verification link is invalid or has expired."})
    if user.email_verified_at is None:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
    return user


# --- self-service password reset -----------------------------------------------------------------------

def request_password_reset(email: str) -> None:
    """Send a reset link if `email` belongs to an active user. The caller always answers the same way."""
    from .models import User

    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None or not user.has_usable_password():
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    send_mail(
        subject="Reset your password",
        message=(f"Hello {user.first_name or ''},\n\nSomeone asked to reset the password for this account. If it was "
                 f"you, choose a new one (the link works once, for {settings.PASSWORD_RESET_TIMEOUT // 3600} hours):\n"
                 f"{_frontend(f'reset-password?uid={uid}&token={token}')}\n\nIf it was not you, ignore this email."),
        from_email=None, recipient_list=[user.email],
    )


def confirm_password_reset(*, uid: str, token: str, new_password: str):
    from .models import User

    bad = ValidationError({"detail": "This reset link is invalid or has expired."})
    try:
        user = User.objects.get(pk=urlsafe_base64_decode(uid).decode(), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, UnicodeDecodeError, OverflowError):
        raise bad
    if not default_token_generator.check_token(user, token):
        raise bad
    try:
        validate_password(new_password, user)
    except Exception as e:
        raise ValidationError({"new_password": list(getattr(e, "messages", [str(e)]))})
    user.set_password(new_password)  # also invalidates this token: it hashes the old password
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    revoke_user_sessions(user)
    return user
