"""Tenant side of support access: a company admin sees who asked for / used access to their data, and can approve,
deny or revoke it. (`support_access.manage`, Company Admin by default.)"""
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.rbac.permissions import HasCompanyPermission

from . import services
from .models import SupportAccessGrant
from .serializers import SupportGrantSerializer


class SupportAccessViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [HasCompanyPermission]
    permission_map = {a: "support_access.manage" for a in ("list", "retrieve", "approve", "deny", "revoke")}
    allow_when_read_only = True
    serializer_class = SupportGrantSerializer
    filterset_fields = ["emergency"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportAccessGrant.objects.none()
        return SupportAccessGrant.objects.filter(company=self.request.company).select_related(
            "company", "staff__user", "ticket", "approved_by")

    @extend_schema(request=None, responses=SupportGrantSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None, **kwargs):
        return Response(SupportGrantSerializer(services.approve_grant(self.get_object(), user=request.user)).data)

    @extend_schema(request=None, responses=SupportGrantSerializer)
    @action(detail=True, methods=["post"])
    def deny(self, request, pk=None, **kwargs):
        return Response(SupportGrantSerializer(services.deny_grant(self.get_object(), user=request.user)).data)

    @extend_schema(request=None, responses=SupportGrantSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None, **kwargs):
        return Response(SupportGrantSerializer(services.revoke_grant(self.get_object(), user=request.user)).data)
