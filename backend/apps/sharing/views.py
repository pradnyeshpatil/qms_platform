from django.http import HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.eight_d_reports.models import EightDReport
from apps.rbac.authorization import can, scope_queryset
from apps.rbac.permissions import HasCompanyPermission

from . import services
from .models import ShareLink
from .serializers import (
    AccessLogSerializer, ShareLinkCreatedSerializer, ShareLinkCreateSerializer, ShareLinkSerializer, UnlockSerializer,
)


class ShareLinkViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                       viewsets.GenericViewSet):
    """Share links for 8D reports (`reports.share`). No edit and no delete: revoke instead, so the history stays.

    The token is returned once, in the create response. `?report=<id>` filters the list.
    """

    permission_classes = [HasCompanyPermission]
    permission_map = {"list": "reports.share", "retrieve": "reports.share", "create": "reports.share",
                      "revoke": "reports.share", "access_log": "reports.share"}
    serializer_class = ShareLinkSerializer
    filterset_fields = ["report"]
    ordering_fields = ["created_at", "expires_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ShareLink.objects.none()
        visible = scope_queryset(self.request.membership, "eight_d_reports.view",
                                 EightDReport.objects.for_company(self.request.company))
        return (ShareLink.objects.filter(company=self.request.company, report__in=visible)
                .select_related("report", "revision", "created_by"))

    @extend_schema(request=ShareLinkCreateSerializer, responses={201: ShareLinkCreatedSerializer})
    def create(self, request, *args, **kwargs):
        s = ShareLinkCreateSerializer(data=request.data, context=self.get_serializer_context())
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        report = d.pop("report")
        if not can(request.membership, "eight_d_reports.view", report):
            raise NotFound
        link, token = services.create_link(company=request.company, user=request.user, report=report,
                                           revision=d.pop("revision", None), **d)
        link.token, link.url = token, services.link_url(token)
        return Response(ShareLinkCreatedSerializer(link).data, status=201)

    @extend_schema(request=None, responses=ShareLinkSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None, **kwargs):
        link = services.revoke_link(self.get_object(), user=request.user)
        return Response(ShareLinkSerializer(link).data)

    @extend_schema(responses=AccessLogSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="access-log")
    def access_log(self, request, pk=None, **kwargs):
        return Response(AccessLogSerializer(self.get_object().access_log.all()[:200], many=True).data)


# --- public (no session, no tenant) ---------------------------------------------------------------

class ShareReadThrottle(AnonRateThrottle):
    scope = "public_share"


class ShareUnlockThrottle(AnonRateThrottle):
    scope = "public_unlock"


class PublicShareView(APIView):
    """Base for the token endpoints: anonymous, throttled, never cached or indexed, 404 for unknown tokens."""

    authz_exempt = "public: the unguessable share token is the credential"
    permission_classes = [AllowAny]
    authentication_classes: list = []  # no session, so no cookie/CSRF surface at all
    throttle_classes = [ShareReadThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        response["X-Robots-Tag"] = "noindex, nofollow"
        response["Referrer-Policy"] = "no-referrer"
        return response

    def link(self, token) -> ShareLink:
        link = services.find_link(token)
        if link is None:
            raise NotFound
        return link

    @staticmethod
    def access_token(request) -> str | None:
        return request.headers.get("X-Share-Access") or request.query_params.get("access")


class PublicShareMetaView(PublicShareView):
    @extend_schema(responses={200: OpenApiResponse(description="Link metadata, no report content")})
    def get(self, request, token):
        link = self.link(token)
        services.ensure_usable(link)
        return Response({
            "company_name": link.company.name, "report_number": link.report.number, "title": link.report.title,
            "revision": link.revision.revision, "requires_password": bool(link.password_hash),
            "allow_download_pdf": link.allow_download_pdf, "expires_at": link.expires_at,
        })


class PublicShareUnlockView(PublicShareView):
    throttle_classes = [ShareUnlockThrottle]

    @extend_schema(request=UnlockSerializer, responses={200: OpenApiResponse(description="{access: token}")})
    def post(self, request, token):
        link = self.link(token)
        s = UnlockSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response({"access": services.unlock(link, s.validated_data.get("password", ""))})


class PublicShareReportView(PublicShareView):
    @extend_schema(responses={200: OpenApiResponse(description="Sanitised snapshot + customer-visible comments")})
    def get(self, request, token):
        link = self.link(token)
        services.require_access(link, self.access_token(request))
        services.record_view(link)
        return Response(services.public_payload(link))


class PublicSharePdfView(PublicShareView):
    @extend_schema(responses={(200, "application/pdf"): bytes})
    def get(self, request, token):
        link = self.link(token)
        services.require_access(link, self.access_token(request))
        data = services.pdf_bytes(link)
        services.record_view(link, services.ShareAccessLog.Outcome.PDF)
        resp = HttpResponse(data, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{link.report.number}-rev{link.revision.revision}.pdf"'
        return resp
