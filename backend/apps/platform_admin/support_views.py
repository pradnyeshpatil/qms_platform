"""Platform side of the support portal: `/api/v1/platform/support/tickets/`. Agents see internal notes here."""
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework import serializers as s
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.support import services
from apps.support.models import Ticket, TicketAttachment
from apps.support.serializers import (
    AgentMessageSerializer, AgentReplySerializer, PlatformTicketDetailSerializer, PlatformTicketSerializer,
)
from apps.support.views import file_response

from .authn import PlatformViewMixin
from .models import PlatformStaff


class AssignSerializer(s.Serializer):
    agent = s.PrimaryKeyRelatedField(queryset=PlatformStaff.objects.all(), allow_null=True)


class StatusSerializer(s.Serializer):
    status = s.ChoiceField(choices=Ticket.Status.choices)


class PrioritySerializer(s.Serializer):
    priority = s.ChoiceField(choices=Ticket.Priority.choices)


class EscalateSerializer(s.Serializer):
    reason = s.CharField(max_length=500, required=False, allow_blank=True, default="")


class PlatformTicketViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    platform_permission_map = {
        "list": "support.view", "retrieve": "support.view", "attachment": "support.view", "reply": "support.manage",
        "assign": "support.manage", "set_status": "support.manage", "set_priority": "support.manage",
        "escalate": "support.manage",
    }
    filterset_fields = ["status", "priority", "category", "company", "assigned_agent"]
    search_fields = ["number", "subject", "company__name"]
    ordering_fields = ["created_at", "last_activity_at", "priority", "status"]

    def get_queryset(self):
        qs = Ticket.objects.select_related("company", "created_by", "assigned_agent__user")
        if self.action == "retrieve":
            qs = qs.prefetch_related("messages__attachments")
        if self.request.query_params.get("mine") in ("1", "true"):
            qs = qs.filter(assigned_agent=self.request.staff)
        if self.request.query_params.get("unassigned") in ("1", "true"):
            qs = qs.filter(assigned_agent__isnull=True)
        return qs

    def get_serializer_class(self):
        return PlatformTicketDetailSerializer if self.action == "retrieve" else PlatformTicketSerializer

    @extend_schema(request=AgentReplySerializer, responses={201: AgentMessageSerializer})
    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        d = AgentReplySerializer(data=request.data)
        d.is_valid(raise_exception=True)
        message = services.agent_reply(self.get_object(), staff=request.staff, body=d.validated_data["body"],
                                       visibility=d.validated_data["visibility"], status=d.validated_data.get("status"),
                                       files=request.FILES.getlist("files"))
        return Response(AgentMessageSerializer(message).data, status=201)

    @extend_schema(request=AssignSerializer, responses=PlatformTicketSerializer)
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        d = AssignSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        ticket = services.assign(self.get_object(), staff=request.staff, agent=d.validated_data["agent"])
        return Response(PlatformTicketSerializer(ticket).data)

    @extend_schema(request=StatusSerializer, responses=PlatformTicketSerializer)
    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        d = StatusSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        return Response(PlatformTicketSerializer(
            services.agent_set_status(self.get_object(), staff=request.staff, status=d.validated_data["status"])).data)

    @extend_schema(request=PrioritySerializer, responses=PlatformTicketSerializer)
    @action(detail=True, methods=["post"], url_path="set-priority")
    def set_priority(self, request, pk=None):
        d = PrioritySerializer(data=request.data)
        d.is_valid(raise_exception=True)
        return Response(PlatformTicketSerializer(
            services.agent_set_priority(self.get_object(), staff=request.staff, priority=d.validated_data["priority"])).data)

    @extend_schema(request=EscalateSerializer, responses=PlatformTicketSerializer)
    @action(detail=True, methods=["post"])
    def escalate(self, request, pk=None):
        d = EscalateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        return Response(PlatformTicketSerializer(
            services.escalate(self.get_object(), staff=request.staff, reason=d.validated_data["reason"])).data)

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    @action(detail=True, methods=["get"], url_path=r"attachments/(?P<attachment_id>[0-9a-f-]{36})")
    def attachment(self, request, pk=None, attachment_id=None):
        att = TicketAttachment.objects.filter(pk=attachment_id, ticket=self.get_object()).first()
        if att is None:
            raise NotFound
        return file_response(att)
