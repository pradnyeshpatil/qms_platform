from rest_framework import serializers

from apps.core.mixins import CompanyScopedPrimaryKeyField
from apps.eight_d_reports.models import EightDReport, ReportRevision

from . import services
from .models import ShareAccessLog, ShareLink


class ShareLinkSerializer(serializers.ModelSerializer):
    report_number = serializers.CharField(source="report.number", read_only=True)
    revision_number = serializers.IntegerField(source="revision.revision", read_only=True)
    revision_kind = serializers.CharField(source="revision.kind", read_only=True)
    has_password = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ShareLink
        fields = ["id", "report", "report_number", "revision", "revision_number", "revision_kind", "token_hint",
                  "recipient_name", "recipient_email", "expires_at", "revoked_at", "has_password",
                  "allow_download_pdf", "notify_on_view", "view_count", "first_viewed_at", "last_viewed_at", "status",
                  "created_by_name", "created_at"]
        read_only_fields = fields

    def get_has_password(self, obj) -> bool:
        return bool(obj.password_hash)

    def get_status(self, obj) -> str:
        return services.link_status(obj)

    def get_created_by_name(self, obj) -> str | None:
        return (obj.created_by.full_name or obj.created_by.email) if obj.created_by_id else None


class ShareLinkCreateSerializer(serializers.Serializer):
    report = CompanyScopedPrimaryKeyField(queryset=EightDReport.objects.all())
    revision = CompanyScopedPrimaryKeyField(queryset=ReportRevision.objects.all(), required=False, allow_null=True)
    expires_in_days = serializers.IntegerField(required=False, min_value=1)
    password = serializers.CharField(required=False, allow_blank=True, min_length=8, max_length=128,
                                     trim_whitespace=False, write_only=True)
    allow_download_pdf = serializers.BooleanField(required=False, default=True)
    notify_on_view = serializers.BooleanField(required=False, default=True)
    recipient_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    recipient_email = serializers.EmailField(required=False, allow_blank=True)


class ShareLinkCreatedSerializer(ShareLinkSerializer):
    """Create response: the only time the raw token and URL are ever shown."""

    token = serializers.CharField(read_only=True)
    url = serializers.CharField(read_only=True)

    class Meta(ShareLinkSerializer.Meta):
        fields = ShareLinkSerializer.Meta.fields + ["token", "url"]
        read_only_fields = fields


class AccessLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShareAccessLog
        fields = ["id", "outcome", "ip_address", "user_agent", "created_at"]
        read_only_fields = fields


class UnlockSerializer(serializers.Serializer):
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False, max_length=128)
