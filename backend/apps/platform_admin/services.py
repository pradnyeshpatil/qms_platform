"""Platform staff, company status and support-access grants."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.services import revoke_user_sessions
from apps.audit import services as company_audit
from apps.notifications.services import notify
from apps.rbac.catalog import ADMIN_ROLE_KEY
from apps.subscriptions import entitlements
from apps.tenants.models import Company, Membership

from . import audit
from .models import PlatformStaff, SupportAccessGrant

MIN_REASON = 10


# --- staff -------------------------------------------------------------------------------------------------

def _password_errors(password, user=None):
    try:
        validate_password(password, user)
    except DjangoValidationError as e:
        raise ValidationError({"password": list(e.messages)})


@transaction.atomic
def create_staff(*, actor, email, password, role, first_name="", last_name="", allowed_ips=None) -> PlatformStaff:
    """A dedicated account: an email that already belongs to a company member is refused (separate realms)."""
    User = get_user_model()
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError({"email": "That email already has an account. Platform staff use a dedicated address."})
    _password_errors(password)
    user = User.objects.create_user(email=email, password=password, first_name=first_name, last_name=last_name,
                                    email_verified_at=timezone.now())
    staff = PlatformStaff.objects.create(user=user, role=role, allowed_ips=allowed_ips or [],
                                         created_by=actor)
    audit.log(staff=actor, action="staff.created", target_type="platform_staff", target_id=staff.pk, label=email,
              changes={"role": role})
    return staff


def _other_active_superadmins(staff) -> int:
    return PlatformStaff.objects.filter(role="superadmin", is_active=True).exclude(pk=staff.pk).count()


@transaction.atomic
def update_staff(staff: PlatformStaff, *, actor, data: dict) -> PlatformStaff:
    new_role = data.get("role", staff.role)
    new_active = data.get("is_active", staff.is_active)
    losing_superadmin = staff.role == "superadmin" and staff.is_active and (new_role != "superadmin" or not new_active)
    if losing_superadmin and not _other_active_superadmins(staff):
        raise ValidationError({"detail": "There must always be at least one active superadmin."})
    changes = {}
    for field in ("role", "is_active", "allowed_ips"):
        if field in data and getattr(staff, field) != data[field]:
            changes[field] = {"from": getattr(staff, field), "to": data[field]}
            setattr(staff, field, data[field])
    if changes:
        staff.save()
        if "is_active" in changes and not staff.is_active or "role" in changes:
            revoke_user_sessions(staff.user)  # a role / deactivation change takes effect immediately
        audit.log(staff=actor, action="staff.updated", target_type="platform_staff", target_id=staff.pk,
                  label=staff.user.email, changes=changes)
    return staff


@transaction.atomic
def reset_staff_mfa(staff: PlatformStaff, *, actor) -> PlatformStaff:
    if staff.pk == actor.pk:
        raise ValidationError({"detail": "You cannot reset your own MFA."})
    staff.totp_secret, staff.mfa_enrolled_at, staff.last_totp_step = "", None, 0
    staff.save(update_fields=["totp_secret", "mfa_enrolled_at", "last_totp_step"])
    revoke_user_sessions(staff.user)
    audit.log(staff=actor, action="staff.mfa_reset", target_type="platform_staff", target_id=staff.pk,
              label=staff.user.email)
    return staff


# --- company status ----------------------------------------------------------------------------------------

def _need_reason(reason: str, field="reason") -> str:
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON:
        raise ValidationError({field: f"Give a reason of at least {MIN_REASON} characters."})
    return reason


@transaction.atomic
def suspend_company(company: Company, *, staff, reason: str) -> Company:
    reason = _need_reason(reason)
    if company.status == Company.Status.SUSPENDED:
        raise ValidationError({"detail": "The company is already suspended."})
    previous, company.status = company.status, Company.Status.SUSPENDED
    company.save(update_fields=["status"])
    audit.log(staff=staff, action="company.suspended", company=company, target_type="company", target_id=company.pk,
              label=company.name, changes={"from": previous, "reason": reason})
    company_audit.log(company=company, action="company.suspended", target_type="company", target_id=company.pk,
                      label=company.name, changes={"by": "platform", "reason": reason})
    return company


@transaction.atomic
def activate_company(company: Company, *, staff, reason: str = "") -> Company:
    if company.status != Company.Status.SUSPENDED:
        raise ValidationError({"detail": "Only suspended companies can be reactivated."})
    sub = entitlements.subscription_of(company)
    company.status = Company.Status.TRIAL if sub and sub.status == "trialing" else Company.Status.ACTIVE
    company.save(update_fields=["status"])
    audit.log(staff=staff, action="company.activated", company=company, target_type="company", target_id=company.pk,
              label=company.name, changes={"reason": reason})
    company_audit.log(company=company, action="company.activated", target_type="company", target_id=company.pk,
                      label=company.name, changes={"by": "platform"})
    return company


# --- support access grants ---------------------------------------------------------------------------------

def company_admins(company):
    return list(Membership.objects.filter(company=company, status="active", role__system_key=ADMIN_ROLE_KEY)
                .select_related("user"))


def _tell_admins(company, title, body, grant):
    notify(company=company, recipients=company_admins(company), type="support_access", title=title, body=body,
           target_type="support_access", target_id=grant.pk, target_label_=company.name)


def _duration(hours) -> int:
    if not isinstance(hours, int) or not 1 <= hours <= settings.PLATFORM_GRANT_MAX_HOURS:
        raise ValidationError({"duration_hours": f"Use 1 to {settings.PLATFORM_GRANT_MAX_HOURS} hours."})
    return hours


def _approve(grant, *, kind, user=None):
    now = timezone.now()
    grant.approved_at, grant.approval_kind, grant.approved_by = now, kind, user
    grant.expires_at = now + timedelta(hours=grant.duration_hours)


@transaction.atomic
def request_grant(*, staff, company, reason, duration_hours, ticket=None) -> SupportAccessGrant:
    reason = _need_reason(reason)
    duration_hours = _duration(duration_hours)
    if ticket is not None and ticket.company_id != company.id:
        raise ValidationError({"ticket": "That ticket belongs to a different company."})
    live = [g for g in SupportAccessGrant.objects.filter(company=company, staff=staff) if g.status in ("pending", "active")]
    if live:
        raise ValidationError({"detail": "You already have a pending or active grant for this company."})
    grant = SupportAccessGrant(company=company, staff=staff, reason=reason, duration_hours=duration_hours, ticket=ticket)
    if ticket is not None:  # the customer opened the ticket asking for help: notify-only (PROJECT_SPEC §28 #8)
        _approve(grant, kind="ticket")
    grant.save()
    audit.log(staff=staff, action="grant.requested", company=company, target_type="support_access_grant",
              target_id=grant.pk, label=company.name,
              changes={"reason": reason, "hours": duration_hours, "ticket": ticket.number if ticket else None,
                       "auto_approved": ticket is not None})
    company_audit.log(company=company, action="support_access.requested", user=staff.user, target_type="support_access",
                      target_id=grant.pk, label=staff.display_name,
                      changes={"reason": reason, "hours": duration_hours, "ticket": ticket.number if ticket else None})
    if ticket is not None:
        _tell_admins(company, "Support access started (ticket)",
                     f"{staff.display_name} can view your data for {duration_hours} h for ticket {ticket.number}.", grant)
    else:
        _tell_admins(company, "Support asks for access to your data",
                     f"{staff.display_name} requested {duration_hours} h of read-only access: {reason}", grant)
    return grant


@transaction.atomic
def emergency_grant(*, staff, company, reason, duration_hours) -> SupportAccessGrant:
    """Superadmin only (checked by the permission). Approved at once, flagged until another superadmin reviews it."""
    reason = _need_reason(reason)
    duration_hours = _duration(duration_hours)
    grant = SupportAccessGrant(company=company, staff=staff, reason=reason, duration_hours=duration_hours,
                               emergency=True)
    _approve(grant, kind="emergency")
    grant.save()
    audit.log(staff=staff, action="grant.emergency", company=company, target_type="support_access_grant",
              target_id=grant.pk, label=company.name, changes={"reason": reason, "hours": duration_hours})
    company_audit.log(company=company, action="support_access.emergency", user=staff.user, target_type="support_access",
                      target_id=grant.pk, label=staff.display_name, changes={"reason": reason, "hours": duration_hours})
    _tell_admins(company, "Emergency support access",
                 f"{staff.display_name} was given emergency read-only access for {duration_hours} h: {reason}", grant)
    return grant


@transaction.atomic
def review_emergency(grant: SupportAccessGrant, *, staff) -> SupportAccessGrant:
    if not grant.emergency or grant.reviewed_at:
        raise ValidationError({"detail": "Not an emergency grant awaiting review."})
    if grant.staff_id == staff.pk:
        raise ValidationError({"detail": "Another superadmin must review your emergency access."})
    grant.reviewed_at, grant.reviewed_by = timezone.now(), staff
    grant.save(update_fields=["reviewed_at", "reviewed_by"])
    audit.log(staff=staff, action="grant.reviewed", company=grant.company, target_type="support_access_grant",
              target_id=grant.pk, label=grant.company.name)
    return grant


@transaction.atomic
def approve_grant(grant: SupportAccessGrant, *, user) -> SupportAccessGrant:
    if grant.status != "pending":
        raise ValidationError({"detail": f"This request is {grant.status}."})
    _approve(grant, kind="customer", user=user)
    grant.save()
    company_audit.log(company=grant.company, user=user, action="support_access.approved", target_type="support_access",
                      target_id=grant.pk, label=grant.staff.display_name, changes={"expires_at": grant.expires_at.isoformat()})
    audit.log(action="grant.approved", company=grant.company, target_type="support_access_grant", target_id=grant.pk,
              label=grant.company.name, actor_name=user.full_name or user.email or "")
    return grant


@transaction.atomic
def deny_grant(grant: SupportAccessGrant, *, user) -> SupportAccessGrant:
    if grant.status != "pending":
        raise ValidationError({"detail": f"This request is {grant.status}."})
    grant.denied_at = timezone.now()
    grant.save(update_fields=["denied_at"])
    company_audit.log(company=grant.company, user=user, action="support_access.denied", target_type="support_access",
                      target_id=grant.pk, label=grant.staff.display_name)
    audit.log(action="grant.denied", company=grant.company, target_type="support_access_grant", target_id=grant.pk,
              label=grant.company.name, actor_name=user.full_name or user.email or "")
    return grant


@transaction.atomic
def revoke_grant(grant: SupportAccessGrant, *, user=None, staff=None) -> SupportAccessGrant:
    if grant.status not in ("pending", "active"):
        raise ValidationError({"detail": f"This grant is already {grant.status}."})
    by = staff.display_name if staff else (user.full_name or user.email or "company admin")
    grant.revoked_at, grant.revoked_by_name = timezone.now(), by
    grant.save(update_fields=["revoked_at", "revoked_by_name"])
    company_audit.log(company=grant.company, user=user, action="support_access.revoked", target_type="support_access",
                      target_id=grant.pk, label=grant.staff.display_name, changes={"by": by})
    audit.log(staff=staff, action="grant.revoked", company=grant.company, target_type="support_access_grant",
              target_id=grant.pk, label=grant.company.name, actor_name=None if staff else by)
    return grant


def require_active_grant(staff: PlatformStaff, company: Company) -> SupportAccessGrant:
    grant = next((g for g in SupportAccessGrant.objects.filter(company=company, staff=staff).order_by("-requested_at")
                  if g.status == "active"), None)
    if grant is None:
        raise PermissionDenied({"detail": "You have no active access grant for this company.", "code": "no_active_grant"})
    return grant


def record_access(grant: SupportAccessGrant, *, staff, what: str, target_type="", target_id=None, label=""):
    """Every read of company data under a grant leaves a trail in BOTH the platform audit log and the company's own."""
    SupportAccessGrant.objects.filter(pk=grant.pk).update(access_count=grant.access_count + 1,
                                                          last_accessed_at=timezone.now())
    company_audit.log(company=grant.company, user=staff.user, action="support_access.viewed", target_type=target_type,
                      target_id=target_id, label=label, changes={"grant": str(grant.pk), "what": what,
                                                                 "staff": staff.display_name})
    audit.log(staff=staff, action="grant.data_viewed", company=grant.company, target_type=target_type,
              target_id=target_id, label=label, changes={"grant": str(grant.pk), "what": what})


@transaction.atomic
def grant_for_ticket(ticket, *, user, duration_hours) -> SupportAccessGrant:
    """The company admin presses "grant access for this ticket": the agent working it can read company data."""
    from . import catalog

    agent = ticket.assigned_agent
    if agent is None or not agent.is_active or not catalog.can(agent.role, "grants.access"):
        raise ValidationError({"detail": "No support agent who can use a grant is assigned to this ticket yet."})
    duration_hours = _duration(duration_hours)
    company = ticket.company
    if any(g.status in ("pending", "active") for g in SupportAccessGrant.objects.filter(company=company, staff=agent)):
        raise ValidationError({"detail": "This agent already has a pending or active grant."})
    grant = SupportAccessGrant(company=company, staff=agent, ticket=ticket, duration_hours=duration_hours,
                               reason=f"Granted by the company for ticket {ticket.number}: {ticket.subject}"[:500])
    _approve(grant, kind="ticket", user=user)
    grant.save()
    company_audit.log(company=company, user=user, action="support_access.approved", target_type="support_access",
                      target_id=grant.pk, label=agent.display_name,
                      changes={"ticket": ticket.number, "expires_at": grant.expires_at.isoformat()})
    audit.log(action="grant.approved", company=company, target_type="support_access_grant", target_id=grant.pk,
              label=company.name, actor_name=user.full_name or user.email or "", changes={"ticket": ticket.number})
    return grant
