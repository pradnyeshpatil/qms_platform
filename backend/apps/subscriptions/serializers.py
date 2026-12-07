from rest_framework import serializers

from . import entitlements
from .models import Plan, Subscription, SubscriptionEvent


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "code", "name", "description", "price", "currency", "interval", "limits", "features",
                  "is_active", "sort_order"]
        read_only_fields = ["id"]

    def validate_limits(self, value):
        if not isinstance(value, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
                                              for v in value.values()):
            raise serializers.ValidationError("Limits must be an object of non-negative numbers.")
        return value

    def validate_features(self, value):
        if not isinstance(value, dict) or any(not isinstance(v, bool) for v in value.values()):
            raise serializers.ValidationError("Features must be an object of true/false values.")
        return value


class SubscriptionEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionEvent
        fields = ["id", "type", "actor_name", "data", "note", "created_at"]


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    effective_status = serializers.SerializerMethodField()
    read_only_mode = serializers.SerializerMethodField()
    in_grace_period = serializers.SerializerMethodField()
    limits = serializers.SerializerMethodField()
    features = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = ["id", "plan", "status", "effective_status", "read_only_mode", "in_grace_period", "started_at",
                  "trial_ends_at", "current_period_end", "grace_days", "limits", "features", "notes"]

    def get_effective_status(self, obj):
        return entitlements.effective_status(obj)

    def get_read_only_mode(self, obj):
        return entitlements.is_read_only(obj.company)

    def get_in_grace_period(self, obj):
        return entitlements.in_grace(obj.company)

    def get_limits(self, obj):
        return entitlements._merged(obj, "limits")

    def get_features(self, obj):
        return entitlements._merged(obj, "features")


class PlatformSubscriptionSerializer(SubscriptionSerializer):
    """Adds the staff-only fields."""

    company_id = serializers.UUIDField(read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_slug = serializers.CharField(source="company.slug", read_only=True)

    class Meta(SubscriptionSerializer.Meta):
        fields = SubscriptionSerializer.Meta.fields + [
            "company_id", "company_name", "company_slug", "overrides", "billing_provider", "external_customer_id",
            "ended_at", "created_at", "updated_at",
        ]
