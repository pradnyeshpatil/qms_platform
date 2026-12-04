from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.rbac.permissions import ANY_MEMBER, HasCompanyPermission

from . import services
from .catalog import TYPES
from .models import Notification, NotificationPreference, ReminderRule
from .serializers import (
    NotificationSerializer, PreferenceItemSerializer, PreferencesWriteSerializer, ReminderRuleSerializer,
)


class NotificationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """My notifications (always the caller's own). `?unread=1` filters to unread."""

    permission_classes = [HasCompanyPermission]
    permission_map = {"list": ANY_MEMBER, "retrieve": ANY_MEMBER, "mark_read": ANY_MEMBER, "read_all": ANY_MEMBER,
                      "unread_count": ANY_MEMBER}
    serializer_class = NotificationSerializer
    filterset_class = None
    filter_backends: list = []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        qs = Notification.objects.filter(company=self.request.company, recipient=self.request.membership)
        if self.request.query_params.get("unread") in ("1", "true"):
            qs = qs.filter(read_at__isnull=True)
        return qs

    @extend_schema(request=None, responses=NotificationSerializer)
    @action(detail=True, methods=["post"], url_path="read")
    def mark_read(self, request, pk=None, **kwargs):
        n = self.get_object()
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response(self.get_serializer(n).data)

    @extend_schema(request=None, responses={200: {"type": "object", "properties": {"updated": {"type": "integer"}}}})
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request, **kwargs):
        n = self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"updated": n})

    @extend_schema(responses={200: {"type": "object", "properties": {"unread": {"type": "integer"}}}})
    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request, **kwargs):
        return Response({"unread": self.get_queryset().filter(read_at__isnull=True).count()})


class PreferencesView(APIView):
    """GET the caller's email preferences for every notification type; PUT to change some."""

    permission_classes = [HasCompanyPermission]
    permission_map = {"get": ANY_MEMBER, "put": ANY_MEMBER}

    def _current(self, membership):
        saved = dict(NotificationPreference.objects.filter(membership=membership).values_list("type", "email_enabled"))
        return [{"type": k, "label": label, "email_enabled": saved.get(k, True)} for k, label in TYPES.items()]

    @extend_schema(responses=PreferenceItemSerializer(many=True))
    def get(self, request, **kwargs):
        return Response(self._current(request.membership))

    @extend_schema(request=PreferencesWriteSerializer, responses=PreferenceItemSerializer(many=True))
    def put(self, request, **kwargs):
        s = PreferencesWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        for item in s.validated_data["preferences"]:
            NotificationPreference.objects.update_or_create(
                membership=request.membership, type=item["type"], defaults={"email_enabled": item["email_enabled"]})
        return Response(self._current(request.membership))


class ReminderRuleViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Company reminder rules (`notifications.configure`). Missing rules are created from defaults on first read."""

    permission_classes = [HasCompanyPermission]
    permission_map = {"list": "notifications.configure", "update": "notifications.configure",
                      "partial_update": "notifications.configure"}
    serializer_class = ReminderRuleSerializer
    lookup_field = "key"
    pagination_class = None
    http_method_names = ["get", "patch", "put", "head", "options"]
    filter_backends: list = []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ReminderRule.objects.none()
        services.rules_for(self.request.company)
        return ReminderRule.objects.filter(company=self.request.company)

    def get_object(self):
        obj = self.get_queryset().filter(key=self.kwargs["key"]).first()
        if obj is None:
            raise NotFound
        return obj

    def list(self, request, **kwargs):
        from .catalog import REMINDER_RULES

        order = list(REMINDER_RULES)
        rows = sorted(self.get_queryset(), key=lambda r: order.index(r.key) if r.key in order else 99)
        return Response(self.get_serializer(rows, many=True).data)

    def perform_update(self, serializer):
        before = {"enabled": serializer.instance.enabled, "days": serializer.instance.days}
        rule = serializer.save()
        after = {"enabled": rule.enabled, "days": rule.days}
        changes = {k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
        if changes:
            audit.log(company=rule.company, user=self.request.user, action="reminder_rule.updated",
                      target_type="reminder_rule", label=rule.key, changes=changes)
