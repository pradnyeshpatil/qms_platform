import uuid

from django.db import models


class Plan(models.Model):
    """A sellable plan. Price and limits are data, never read from settings by feature code (PROJECT_SPEC §18).

    `limits`: {"storage_gb": 5, "max_file_mb": 25, "max_custom_fields": 200, "max_share_links": 500}
    `features`: {"custom_fields": true, "share_links": true}
    A missing limit key means "no limit"; a missing feature key means "not included".
    """

    class Interval(models.TextChoices):
        MONTH = "month"
        YEAR = "year"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    interval = models.CharField(max_length=10, choices=Interval.choices, default=Interval.MONTH)
    limits = models.JSONField(default=dict, blank=True)
    features = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)  # inactive plans cannot be newly assigned; existing subscribers keep them
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "price", "code"]

    def __str__(self):
        return self.name


class Subscription(models.Model):
    """One per company. Managed manually from the platform admin area; `billing_provider` /
    `external_customer_id` are reserved for a payment gateway later."""

    class Status(models.TextChoices):
        TRIALING = "trialing"
        ACTIVE = "active"
        PAST_DUE = "past_due"
        CANCELLED = "cancelled"  # keeps access until current_period_end
        EXPIRED = "expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.OneToOneField("tenants.Company", on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TRIALING)
    started_at = models.DateTimeField()
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)  # null on an active subscription = no end date
    ended_at = models.DateTimeField(null=True, blank=True)  # when it was expired / cancelled without a period end
    grace_days = models.PositiveIntegerField(null=True, blank=True)  # null = SUBSCRIPTION_GRACE_DAYS
    overrides = models.JSONField(default=dict, blank=True)  # {"limits": {...}, "features": {...}} on top of the plan
    notes = models.TextField(blank=True)
    billing_provider = models.CharField(max_length=40, blank=True)
    external_customer_id = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["status"])]


class SubscriptionEvent(models.Model):
    """Append-style history of everything that changed a subscription."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE, related_name="events")
    type = models.CharField(max_length=40)  # created, plan_changed, status_changed, trial_extended, period_set, overrides_set, expired
    actor_name = models.CharField(max_length=200, blank=True)  # "system" for automatic changes
    data = models.JSONField(default=dict, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
