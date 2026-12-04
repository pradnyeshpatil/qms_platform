import uuid

from django.conf import settings
from django.db import models


class ShareLink(models.Model):
    """Customer-facing, view-only link to one immutable 8D revision (PROJECT_SPEC §15).

    Only the SHA-256 of the token is stored; the token itself is shown once, at creation.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("tenants.Company", on_delete=models.CASCADE, related_name="+")
    report = models.ForeignKey("eight_d_reports.EightDReport", on_delete=models.CASCADE, related_name="share_links")
    revision = models.ForeignKey("eight_d_reports.ReportRevision", on_delete=models.CASCADE, related_name="share_links")
    token_hash = models.CharField(max_length=64, unique=True)
    token_hint = models.CharField(max_length=8)  # first characters, so the owner can tell links apart in a list
    recipient_name = models.CharField(max_length=200, blank=True)
    recipient_email = models.EmailField(blank=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    password_hash = models.CharField(max_length=256, blank=True)
    allow_download_pdf = models.BooleanField(default=True)
    notify_on_view = models.BooleanField(default=True)
    view_count = models.PositiveIntegerField(default=0)
    first_viewed_at = models.DateTimeField(null=True, blank=True)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "report", "-created_at"])]


class ShareAccessLog(models.Model):
    """Every attempt against a link, successful or not."""

    class Outcome(models.TextChoices):
        VIEWED = "viewed"
        PDF = "pdf"
        UNLOCKED = "unlocked"
        BAD_PASSWORD = "bad_password"
        LOCKED = "locked"
        DENIED = "denied"  # missing / invalid access token on a password-protected link

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    link = models.ForeignKey(ShareLink, on_delete=models.CASCADE, related_name="access_log")
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["link", "outcome", "-created_at"])]
