from rest_framework import serializers

from .catalog import REMINDER_RULES, TYPES
from .models import Notification, ReminderRule


class NotificationSerializer(serializers.ModelSerializer):
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "type", "title", "body", "target_type", "target_id", "target_label", "actor_name", "is_read",
                  "read_at", "created_at"]
        read_only_fields = fields

    def get_is_read(self, obj) -> bool:
        return obj.read_at is not None


class PreferenceItemSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=sorted(TYPES))
    email_enabled = serializers.BooleanField()


class PreferencesWriteSerializer(serializers.Serializer):
    preferences = PreferenceItemSerializer(many=True)


class ReminderRuleSerializer(serializers.ModelSerializer):
    label = serializers.SerializerMethodField()
    mode = serializers.SerializerMethodField()
    days = serializers.IntegerField(min_value=1, max_value=60)

    class Meta:
        model = ReminderRule
        fields = ["key", "label", "mode", "enabled", "days"]
        read_only_fields = ["key"]

    def get_label(self, obj) -> str:
        return REMINDER_RULES[obj.key]["label"]

    def get_mode(self, obj) -> str:
        return REMINDER_RULES[obj.key]["mode"]
