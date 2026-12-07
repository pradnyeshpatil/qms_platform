from rest_framework import serializers

from .models import Ticket, TicketAttachment, TicketMessage


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketAttachment
        fields = ["id", "original_name", "content_type", "size", "created_at"]


class MessageSerializer(serializers.ModelSerializer):
    """Customer-facing: has no `visibility` field because only public messages are ever serialised with it."""

    attachments = AttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = TicketMessage
        fields = ["id", "author_name", "is_staff_message", "body", "created_at", "attachments"]


class TicketSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    assigned_agent_name = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["id", "number", "subject", "category", "priority", "status", "created_by_name", "assigned_agent_name",
                  "related_target_type", "related_target_id", "related_label", "created_at", "updated_at",
                  "last_activity_at", "resolved_at", "closed_at"]

    def get_created_by_name(self, obj):
        return (obj.created_by.full_name or obj.created_by.email) if obj.created_by else ""

    def get_assigned_agent_name(self, obj):
        return obj.assigned_agent.user.first_name or "Support" if obj.assigned_agent else ""


class TicketDetailSerializer(TicketSerializer):
    messages = serializers.SerializerMethodField()

    class Meta(TicketSerializer.Meta):
        fields = TicketSerializer.Meta.fields + ["messages"]

    def get_messages(self, obj):
        from .services import public_messages

        return MessageSerializer(public_messages(obj), many=True).data


class TicketCreateSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=10000)
    category = serializers.ChoiceField(choices=Ticket.Category.choices, default="question")
    priority = serializers.ChoiceField(choices=Ticket.Priority.choices, default="normal")
    related_target_type = serializers.ChoiceField(choices=["complaint", "eight_d_report"], required=False)
    related_target_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if ("related_target_type" in attrs) != ("related_target_id" in attrs):
            raise serializers.ValidationError({"related_target_id": "Give both the related record type and id."})
        return attrs


class ReplySerializer(serializers.Serializer):
    body = serializers.CharField(max_length=10000)


class GrantForTicketSerializer(serializers.Serializer):
    duration_hours = serializers.IntegerField(min_value=1, default=24)


# --- platform side -----------------------------------------------------------------------------------------

class AgentMessageSerializer(MessageSerializer):
    class Meta(MessageSerializer.Meta):
        fields = MessageSerializer.Meta.fields + ["visibility"]


class PlatformTicketSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_slug = serializers.CharField(source="company.slug", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    assigned_agent_name = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["id", "number", "subject", "category", "priority", "status", "company_id", "company_name",
                  "company_slug", "created_by_name", "assigned_agent", "assigned_agent_name", "related_target_type",
                  "related_target_id", "related_label", "escalated_at", "created_at", "updated_at", "last_activity_at",
                  "resolved_at", "closed_at"]

    def get_created_by_name(self, obj):
        return (obj.created_by.full_name or obj.created_by.email) if obj.created_by else ""

    def get_assigned_agent_name(self, obj):
        return obj.assigned_agent.display_name if obj.assigned_agent else ""


class PlatformTicketDetailSerializer(PlatformTicketSerializer):
    messages = AgentMessageSerializer(many=True, read_only=True)

    class Meta(PlatformTicketSerializer.Meta):
        fields = PlatformTicketSerializer.Meta.fields + ["messages"]


class AgentReplySerializer(serializers.Serializer):
    body = serializers.CharField(max_length=10000)
    visibility = serializers.ChoiceField(choices=["public", "internal"], default="public")
    status = serializers.ChoiceField(choices=Ticket.Status.choices, required=False)
