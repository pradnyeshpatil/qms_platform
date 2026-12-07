"""Tenant side of the support portal: `/api/v1/c/{slug}/support/tickets/`. Customers never receive internal notes:
messages are only ever read through `services.public_messages`."""
from django.http import FileResponse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.platform_admin import services as platform_services
from apps.rbac.permissions import HasCompanyPermission

from . import services
from .models import Ticket, TicketAttachment
from .serializers import (
    GrantForTicketSerializer, MessageSerializer, ReplySerializer, TicketCreateSerializer, TicketDetailSerializer,
    TicketSerializer,
)


class TicketViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Anyone with `support.create` sees and works on all of their company's tickets."""

    permission_classes = [HasCompanyPermission]
    permission_map = {"list": "support.create", "retrieve": "support.create", "create": "support.create",
                      "reply": "support.create", "close": "support.create", "attachment": "support.create",
                      "grant_access": "support_access.manage"}
    allow_when_read_only = True  # an expired workspace must still be able to ask for help
    serializer_class = TicketSerializer
    filterset_fields = ["status", "priority", "category"]
    search_fields = ["number", "subject"]
    ordering_fields = ["created_at", "last_activity_at", "priority", "status"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Ticket.objects.none()
        return Ticket.objects.for_company(self.request.company).select_related("created_by", "assigned_agent__user")

    def get_serializer_class(self):
        return TicketDetailSerializer if self.action == "retrieve" else TicketSerializer

    @extend_schema(request=TicketCreateSerializer, responses={201: TicketDetailSerializer})
    def create(self, request, *args, **kwargs):
        s = TicketCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        ticket = services.create_ticket(
            company=request.company, membership=request.membership, subject=d["subject"], description=d["description"],
            category=d["category"], priority=d["priority"], related_type=d.get("related_target_type", ""),
            related_id=d.get("related_target_id"), files=request.FILES.getlist("files"),
        )
        return Response(TicketDetailSerializer(ticket).data, status=201)

    @extend_schema(request=ReplySerializer, responses={201: MessageSerializer})
    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None, **kwargs):
        s = ReplySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        message = services.customer_reply(self.get_object(), membership=request.membership, body=s.validated_data["body"],
                                          files=request.FILES.getlist("files"))
        return Response(MessageSerializer(message).data, status=201)

    @extend_schema(request=None, responses=TicketSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None, **kwargs):
        return Response(TicketSerializer(services.customer_close(self.get_object(), user=request.user)).data)

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    @action(detail=True, methods=["get"], url_path=r"attachments/(?P<attachment_id>[0-9a-f-]{36})")
    def attachment(self, request, pk=None, attachment_id=None, **kwargs):
        ticket = self.get_object()
        att = TicketAttachment.objects.filter(pk=attachment_id, ticket=ticket, message__visibility="public").first()
        if att is None:
            raise NotFound
        return file_response(att)

    @extend_schema(request=GrantForTicketSerializer, responses={201: {"type": "object"}})
    @action(detail=True, methods=["post"], url_path="grant-access")
    def grant_access(self, request, pk=None, **kwargs):
        """The company admin lets the agent working this ticket read company data for a limited time."""
        from apps.platform_admin.serializers import SupportGrantSerializer

        s = GrantForTicketSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        grant = platform_services.grant_for_ticket(self.get_object(), user=request.user,
                                                   duration_hours=s.validated_data["duration_hours"])
        return Response(SupportGrantSerializer(grant).data, status=201)


def file_response(att: TicketAttachment) -> FileResponse:
    response = FileResponse(att.file.open("rb"), as_attachment=True, filename=att.original_name,
                            content_type=att.content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
