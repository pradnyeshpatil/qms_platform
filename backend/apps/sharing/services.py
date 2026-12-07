"""Customer share links: creation, token handling, brute-force protection, and the public (sanitised) payload."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit import services as audit
from apps.comments.models import Comment
from apps.core.context import get_request_context
from apps.eight_d_reports.pdf import render_revision_pdf
from apps.notifications.services import membership_of, notify
from apps.subscriptions import entitlements

from .exceptions import EmailNotVerified, LinkExpired, LinkLocked, LinkRevoked, PasswordRequired
from .models import ShareAccessLog, ShareLink

ACCESS_SALT = "sharing.access"
# Internal bookkeeping that means nothing to a customer (ids are dropped everywhere except inside custom_data).
_DROP_KEYS = {"id", "version", "ip_address", "created_by", "sort_order"}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def link_url(token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/s/{token}"


def link_status(link: ShareLink) -> str:
    if link.revoked_at is not None:
        return "revoked"
    return "expired" if link.expires_at <= timezone.now() else "active"


# --- owner side --------------------------------------------------------------------------------

@transaction.atomic
def create_link(*, company, user, report, revision=None, expires_in_days=None, password="", allow_download_pdf=True,
                recipient_name="", recipient_email="", notify_on_view=True) -> tuple[ShareLink, str]:
    if not user.email_verified:
        raise EmailNotVerified()
    entitlements.require_feature(company, "share_links", "Customer share links")
    entitlements.check_count_limit(
        company, "max_share_links",
        ShareLink.objects.filter(company=company, revoked_at__isnull=True, expires_at__gt=timezone.now()).count(),
        label="active share links")
    if revision is None:
        revision = report.revisions.order_by("-revision", "-created_at").first()
        if revision is None:
            raise ValidationError({"revision": "This report has no approved or submitted revision to share yet."})
    elif revision.report_id != report.id:
        raise ValidationError({"revision": "That revision belongs to a different report."})
    days = expires_in_days or settings.SHARE_LINK_DEFAULT_DAYS
    if not 1 <= days <= settings.SHARE_LINK_MAX_DAYS:
        raise ValidationError({"expires_in_days": f"Use 1 to {settings.SHARE_LINK_MAX_DAYS} days."})
    token = secrets.token_urlsafe(32)  # 256 bits from the OS CSPRNG
    link = ShareLink.objects.create(
        company=company, report=report, revision=revision, token_hash=hash_token(token), token_hint=token[:6],
        recipient_name=recipient_name, recipient_email=recipient_email,
        expires_at=timezone.now() + timedelta(days=days), password_hash=make_password(password) if password else "",
        allow_download_pdf=allow_download_pdf, notify_on_view=notify_on_view, created_by=user,
    )
    audit.log(company=company, user=user, action="share_link.created", target=report,
              changes={"revision": revision.revision, "expires_at": link.expires_at.isoformat(),
                       "password_protected": bool(password), "pdf": allow_download_pdf,
                       "recipient": recipient_email or recipient_name or None})
    return link, token


@transaction.atomic
def revoke_link(link: ShareLink, *, user) -> ShareLink:
    if link.revoked_at is None:
        link.revoked_at = timezone.now()
        link.save(update_fields=["revoked_at"])
        audit.log(company=link.company, user=user, action="share_link.revoked", target=link.report,
                  changes={"revision": link.revision.revision, "token_hint": link.token_hint})
    return link


# --- public side -------------------------------------------------------------------------------

def find_link(token: str) -> ShareLink | None:
    """Constant-time confirmation on top of the indexed hash lookup."""
    digest = hash_token(token or "")
    link = (ShareLink.objects.select_related("company", "report", "revision", "created_by")
            .filter(token_hash=digest).first())
    if link is None or not hmac.compare_digest(link.token_hash, digest):
        return None
    return link


def ensure_usable(link: ShareLink) -> None:
    if link.company.status not in ("trial", "active"):  # a suspended or cancelled company stops serving its links
        raise LinkRevoked()
    status = link_status(link)
    if status == "revoked":
        raise LinkRevoked()
    if status == "expired":
        raise LinkExpired()


def _log(link, outcome) -> None:
    ctx = get_request_context()
    ShareAccessLog.objects.create(link=link, outcome=outcome, ip_address=ctx.get("ip_address"),
                                  user_agent=ctx.get("user_agent", ""))


def _locked(link) -> bool:
    since = timezone.now() - timedelta(minutes=settings.SHARE_PASSWORD_LOCK_MINUTES)
    return link.access_log.filter(outcome=ShareAccessLog.Outcome.BAD_PASSWORD, created_at__gte=since).count() \
        >= settings.SHARE_PASSWORD_MAX_FAILURES


def unlock(link: ShareLink, password: str) -> str:
    """Check the password (if any) and return a short-lived access token bound to this link."""
    ensure_usable(link)
    if link.password_hash:
        if _locked(link):
            _log(link, ShareAccessLog.Outcome.LOCKED)
            raise LinkLocked()
        if not check_password(password or "", link.password_hash):
            _log(link, ShareAccessLog.Outcome.BAD_PASSWORD)
            raise ValidationError({"password": "That password is not right."})
    _log(link, ShareAccessLog.Outcome.UNLOCKED)
    return signing.dumps({"l": str(link.pk)}, salt=ACCESS_SALT)


def require_access(link: ShareLink, access: str | None) -> None:
    ensure_usable(link)
    if not link.password_hash:
        return
    try:
        ok = signing.loads(access or "", salt=ACCESS_SALT, max_age=settings.SHARE_ACCESS_TOKEN_SECONDS)["l"] == str(link.pk)
    except (signing.BadSignature, KeyError):
        ok = False
    if not ok:
        _log(link, ShareAccessLog.Outcome.DENIED)
        raise PasswordRequired()


def _clean(value):
    if isinstance(value, dict):
        return {k: (v if k == "custom_data" else _clean(v)) for k, v in value.items()
                if k not in _DROP_KEYS and not k.endswith("_id")}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def public_payload(link: ShareLink) -> dict:
    """What the customer may see: the frozen snapshot (as in the PDF) and customer-visible comments only."""
    comments = (Comment.objects.for_company(link.company)
                .filter(target_type="eight_d_report", target_id=link.report_id,
                        visibility=Comment.Visibility.CUSTOMER_VISIBLE)
                .select_related("author__user").order_by("created_at"))
    return {
        "company_name": link.company.name,
        "revision": link.revision.revision, "kind": link.revision.kind,
        "shared_at": link.created_at, "expires_at": link.expires_at, "allow_download_pdf": link.allow_download_pdf,
        "report": _clean(link.revision.snapshot),
        "comments": [{"author": c.author.display_name if c.author_id else "", "body": c.body, "created_at": c.created_at}
                     for c in comments],
    }


def record_view(link: ShareLink, outcome=ShareAccessLog.Outcome.VIEWED) -> None:
    now = timezone.now()
    first = link.first_viewed_at is None
    ShareLink.objects.filter(pk=link.pk).update(view_count=F("view_count") + 1, last_viewed_at=now,
                                                first_viewed_at=link.first_viewed_at or now)
    _log(link, outcome)
    if first and link.notify_on_view and outcome == ShareAccessLog.Outcome.VIEWED:
        creator = membership_of(link.company, link.created_by)
        who = link.recipient_name or link.recipient_email or "The customer"
        notify(company=link.company, recipients=[creator], type="share_viewed", target=link.report,
               title=f"{who} opened your shared report {link.report.number}",
               body=f"The link to revision {link.revision.revision} was opened for the first time.")


def pdf_bytes(link: ShareLink) -> bytes:
    if not link.allow_download_pdf:
        raise PermissionDenied("PDF download is not enabled for this link.")
    return render_revision_pdf(link.revision)
