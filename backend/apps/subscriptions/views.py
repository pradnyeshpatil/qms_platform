"""Tenant side: a company admin can see their plan, limits and usage (read-only; changes go through the platform)."""
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.rbac.permissions import HasCompanyPermission

from . import services
from .serializers import SubscriptionSerializer


class MySubscriptionView(APIView):
    permission_classes = [HasCompanyPermission]
    required_permission = "settings.manage"
    allow_when_read_only = True

    @extend_schema(responses=SubscriptionSerializer)
    def get(self, request, **kwargs):
        sub = services.ensure_subscription(request.company)
        data = SubscriptionSerializer(sub).data
        data["usage"] = services.usage(request.company)
        return Response(data)
