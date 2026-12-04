import uuid

from django.db import models


class Notification(models.Model):
    """One in-app notification for one member. Written inside the domain transaction; email is sent after commit."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("tenants.Company", on_delete=models.CASCADE, related_name="+")
    recipient = models.ForeignKey("tenants.Membership", on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=40)
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.UUIDField(null=True, blank=True)
    target_label = models.CharField(max_length=255, blank=True)
    actor_name = models.CharField(max_length=200, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "recipient", "read_at", "-created_at"])]

    def __str__(self):
        return f"{self.type} -> {self.recipient_id}"


class NotificationPreference(models.Model):
    """Per-member, per-type email switch. No row = default (email on)."""

    membership = models.ForeignKey("tenants.Membership", on_delete=models.CASCADE, related_name="notification_prefs")
    type = models.CharField(max_length=40)
    email_enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "type"], name="uniq_notification_pref")]


class ReminderRule(models.Model):
    """Company-level deadline reminder setting. Rows are created lazily from catalog defaults."""

    company = models.ForeignKey("tenants.Company", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=40)
    enabled = models.BooleanField(default=True)
    days = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "key"], name="uniq_reminder_rule")]


class ReminderLog(models.Model):
    """Deduplication ledger: the unique key is claimed (INSERT) before a reminder is sent."""

    company = models.ForeignKey("tenants.Company", on_delete=models.CASCADE, related_name="+")
    rule_key = models.CharField(max_length=40)
    target_type = models.CharField(max_length=40)
    target_id = models.UUIDField()
    recipient = models.ForeignKey("tenants.Membership", on_delete=models.CASCADE, related_name="+")
    window = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "rule_key", "target_type", "target_id", "recipient", "window"],
                name="uniq_reminder_log",
            )
        ]
