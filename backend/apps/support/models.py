import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel


class Ticket(TenantModel):
    """A support ticket a company opened with the platform team (PROJECT_SPEC §17)."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_CUSTOMER = "waiting_customer", "Waiting for customer"
        WAITING_SUPPORT = "waiting_support", "Waiting for support"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"
        URGENT = "urgent"

    class Category(models.TextChoices):
        QUESTION = "question"
        PROBLEM = "problem"
        ACCOUNT = "account"
        BILLING = "billing"
        FEATURE = "feature_request"
        OTHER = "other"

    number = models.CharField(max_length=20)  # TCK-2026-00001, unique per company
    subject = models.CharField(max_length=200)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.QUESTION)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    assigned_agent = models.ForeignKey("platform_admin.PlatformStaff", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="tickets")
    related_target_type = models.CharField(max_length=40, blank=True)  # complaint | eight_d_report (a pointer only: no access)
    related_target_id = models.UUIDField(null=True, blank=True)
    related_label = models.CharField(max_length=255, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-last_activity_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_ticket_company_number")]
        indexes = [models.Index(fields=["company", "status", "-last_activity_at"]),
                   models.Index(fields=["status", "-last_activity_at"])]

    def __str__(self):
        return f"{self.number} {self.subject}"


class TicketMessage(models.Model):
    """`internal` notes are for the platform team only; customer-facing code never selects them."""

    class Visibility(models.TextChoices):
        PUBLIC = "public"
        INTERNAL = "internal"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="messages")
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.PUBLIC)
    author_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")  # a company member
    author_staff = models.ForeignKey("platform_admin.PlatformStaff", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    author_name = models.CharField(max_length=200)
    is_staff_message = models.BooleanField(default=False)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


def _upload_to(instance, filename):  # never use the client filename on disk
    return f"support/{instance.ticket.company_id}/{instance.ticket_id}/{uuid.uuid4().hex}"


class TicketAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="attachments")
    message = models.ForeignKey(TicketMessage, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=_upload_to, max_length=255)
    original_name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
