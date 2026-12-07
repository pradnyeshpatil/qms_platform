from rest_framework import serializers

from apps.tenants.models import Company

from .models import PlatformAuditLog, PlatformStaff, SupportAccessGrant


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=12)


class StaffSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    mfa_enrolled = serializers.BooleanField(read_only=True)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = PlatformStaff
        fields = ["id", "email", "first_name", "last_name", "role", "is_active", "mfa_enrolled", "allowed_ips",
                  "permissions", "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_permissions(self, obj):
        from .catalog import ROLE_PERMISSIONS

        return sorted(ROLE_PERMISSIONS.get(obj.role, ()))


class StaffCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=PlatformStaff.Role.choices)
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    allowed_ips = serializers.ListField(child=serializers.CharField(max_length=64), required=False, default=list)


class StaffUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=PlatformStaff.Role.choices, required=False)
    is_active = serializers.BooleanField(required=False)
    allowed_ips = serializers.ListField(child=serializers.CharField(max_length=64), required=False)

    def validate_allowed_ips(self, value):
        import ipaddress

        for rule in value:
            try:
                ipaddress.ip_network(rule.strip(), strict=False)
            except ValueError:
                raise serializers.ValidationError(f"'{rule}' is not an IP address or network.")
        return [r.strip() for r in value]


class CompanyListSerializer(serializers.ModelSerializer):
    """Metadata only: never complaint, 8D, customer or attachment content."""

    plan = serializers.SerializerMethodField()
    subscription_status = serializers.SerializerMethodField()
    member_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Company
        fields = ["id", "name", "slug", "status", "country", "timezone", "trial_ends_at", "created_at", "plan",
                  "subscription_status", "member_count"]

    def get_plan(self, obj):
        sub = getattr(obj, "subscription", None)
        return sub.plan.code if sub else None

    def get_subscription_status(self, obj):
        from apps.subscriptions import entitlements

        sub = getattr(obj, "subscription", None)
        return entitlements.effective_status(sub) if sub else None


class CompanyDetailSerializer(CompanyListSerializer):
    contact_email = serializers.EmailField(source="email", read_only=True)

    class Meta(CompanyListSerializer.Meta):
        fields = CompanyListSerializer.Meta.fields + ["contact_email", "phone"]


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PlatformAuditSerializer(serializers.ModelSerializer):
    company_name = serializers.SerializerMethodField()

    class Meta:
        model = PlatformAuditLog
        fields = ["id", "actor_staff_id", "actor_name", "action", "company_id", "company_name", "target_type",
                  "target_id", "target_label", "changes", "ip_address", "request_id", "created_at"]

    def get_company_name(self, obj):
        return getattr(obj, "_company_name", None)


class SupportGrantSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    staff_name = serializers.CharField(source="staff.display_name", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    ticket_number = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SupportAccessGrant
        fields = ["id", "company_id", "company_name", "staff_id", "staff_name", "reason", "scope", "status",
                  "ticket_number", "requested_at", "duration_hours", "approved_at", "approved_by_name", "approval_kind",
                  "expires_at", "denied_at", "revoked_at", "revoked_by_name", "emergency", "reviewed_at",
                  "access_count", "last_accessed_at"]

    def get_ticket_number(self, obj):
        return obj.ticket.number if obj.ticket_id else None

    def get_approved_by_name(self, obj):
        return (obj.approved_by.full_name or obj.approved_by.email) if obj.approved_by_id else None


class GrantRequestSerializer(serializers.Serializer):
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    reason = serializers.CharField(max_length=1000)
    duration_hours = serializers.IntegerField()
    ticket = serializers.UUIDField(required=False)


class EmergencyGrantSerializer(serializers.Serializer):
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    reason = serializers.CharField(max_length=1000)
    duration_hours = serializers.IntegerField()
