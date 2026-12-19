import uuid

from django.conf import settings
from django.db import models


class SocialIdentity(models.Model):
    """A provider account (Google) linked to a user. The provider's `sub` is the identity; the email is only
    a hint that can change, so matching never relies on it after the first link."""

    class Provider(models.TextChoices):
        GOOGLE = "google"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="social_identities")
    provider = models.CharField(max_length=10, choices=Provider.choices)
    subject = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "subject"], name="uniq_social_provider_subject"),
            models.UniqueConstraint(fields=["user", "provider"], name="uniq_social_user_provider"),
        ]

    def __str__(self):
        return f"{self.provider}:{self.user_id}"
