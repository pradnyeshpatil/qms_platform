import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.audit.models import AppendOnlyQuerySet


class PlatformStaff(models.Model):
    """A member of the platform team. A dedicated User with no company membership; signs in on a separate route with
    mandatory TOTP (PROJECT_SPEC §4, §16)."""

    class Role(models.TextChoices):
        SUPERADMIN = "superadmin"
        SUPPORT_AGENT = "support_agent"
        BILLING = "billing"
        READ_ONLY_ANALYTICS = "read_only_analytics"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="platform_staff")
    role = models.CharField(max_length=30, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    totp_secret = models.TextField(blank=True)  # Fernet-encrypted; empty until MFA is enrolled
    mfa_enrolled_at = models.DateTimeField(null=True, blank=True)
    last_totp_step = models.BigIntegerField(default=0)  # a code can be used once (replay protection)
    allowed_ips = models.JSONField(default=list, blank=True)  # [] = any (the global PLATFORM_IP_ALLOWLIST still applies)
    created_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def mfa_enrolled(self) -> bool:
        return bool(self.totp_secret) and self.mfa_enrolled_at is not None

    @property
    def display_name(self):
        return self.user.full_name or self.user.email or str(self.id)

    def __str__(self):
        return f"{self.display_name} ({self.role})"


class PlatformAuditLog(models.Model):
    """Append-only record of what platform staff did (enforced like the tenant ActivityLog, incl. a DB trigger)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor_staff_id = models.UUIDField(null=True, blank=True)
    actor_name = models.CharField(max_length=200, blank=True)
    action = models.CharField(max_length=60)
    company = models.ForeignKey("tenants.Company", null=True, blank=True, on_delete=models.DO_NOTHING,
                                db_constraint=False, related_name="+")
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.UUIDField(null=True, blank=True)
    target_label = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "-created_at"]), models.Index(fields=["action"])]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("PlatformAuditLog is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("PlatformAuditLog is append-only.")


class SupportAccessGrant(models.Model):
    """Time-limited, reason-recorded permission for one staff member to read one company's data (§16).

    Pending until a company admin approves, unless it is ticket-initiated (the customer asked for help: approved
    automatically, admins notified) or a superadmin uses emergency access (approved, flagged for review).
    """

    class Scope(models.TextChoices):
        READ_ONLY = "read_only"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("tenants.Company", on_delete=models.CASCADE, related_name="support_grants")
    staff = models.ForeignKey(PlatformStaff, on_delete=models.PROTECT, related_name="grants")
    reason = models.TextField()
    scope = models.CharField(max_length=20, choices=Scope.choices, default=Scope.READ_ONLY)
    ticket = models.ForeignKey("support.Ticket", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    requested_at = models.DateTimeField(default=timezone.now)
    duration_hours = models.PositiveIntegerField()
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    approval_kind = models.CharField(max_length=20, blank=True)  # customer | ticket | emergency
    expires_at = models.DateTimeField(null=True, blank=True)  # set when approved: approval time + duration
    denied_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by_name = models.CharField(max_length=200, blank=True)
    emergency = models.BooleanField(default=False)
    reviewed_at = models.DateTimeField(null=True, blank=True)  # emergency grants: when another superadmin reviewed it
    reviewed_by = models.ForeignKey(PlatformStaff, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    access_count = models.PositiveIntegerField(default=0)
    last_accessed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at", "-id"]
        indexes = [models.Index(fields=["company", "-requested_at"]), models.Index(fields=["staff", "company"])]

    @property
    def status(self) -> str:
        now = timezone.now()
        if self.revoked_at:
            return "revoked"
        if self.denied_at:
            return "denied"
        if self.approved_at is None:
            return "pending"
        return "expired" if self.expires_at <= now else "active"
