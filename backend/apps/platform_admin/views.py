"""Platform admin API: `/api/v1/platform/`. Separate realm from the tenant API (own sign-in, own permission catalog).
Default views expose metadata only; company data is reachable only through an active SupportAccessGrant."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework import serializers as drf_serializers
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.accounts.views import CsrfOnlySessionAuthentication
from apps.attachments.models import Attachment
from apps.complaints.models import Complaint
from apps.eight_d_reports.models import EightDReport
from apps.subscriptions import entitlements
from apps.subscriptions import services as subscription_services
from apps.subscriptions.models import Plan, Subscription
from apps.subscriptions.serializers import (
    PlanSerializer, PlatformSubscriptionSerializer, SubscriptionEventSerializer,
)
from apps.support.models import Ticket
from apps.tenants.models import Company, Membership

from . import authn, services
from .authn import ANY_STAFF, PlatformViewMixin
from .models import PlatformAuditLog, PlatformStaff, SupportAccessGrant
from .serializers import (
    CodeSerializer, CompanyDetailSerializer, CompanyListSerializer, EmergencyGrantSerializer, GrantRequestSerializer,
    LoginSerializer, PlatformAuditSerializer, ReasonSerializer, StaffCreateSerializer, StaffSerializer,
    StaffUpdateSerializer, SupportGrantSerializer,
)


class PlatformAuthThrottle(AnonRateThrottle):
    scope = "platform_auth"


# --- sign-in (public routes; the password / TOTP code are the credentials) -----------------------------------

class _AuthStep(APIView):
    authz_exempt = "public: platform sign-in step"
    permission_classes = [AllowAny]
    authentication_classes = [CsrfOnlySessionAuthentication]
    throttle_classes = [PlatformAuthThrottle]


class LoginView(_AuthStep):
    @extend_schema(request=LoginSerializer, responses={200: OpenApiResponse(description="{next: mfa_setup|mfa_verify}")})
    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(authn.begin_login(request, s.validated_data["email"], s.validated_data["password"]))


class MfaSetupStartView(_AuthStep):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="{secret, otpauth_uri}")})
    def post(self, request):
        return Response(authn.setup_start(request))


class MfaSetupConfirmView(_AuthStep):
    @extend_schema(request=CodeSerializer, responses={200: StaffSerializer})
    def post(self, request):
        s = CodeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(StaffSerializer(authn.setup_confirm(request, s.validated_data["code"])).data)


class MfaVerifyView(_AuthStep):
    @extend_schema(request=CodeSerializer, responses={200: StaffSerializer})
    def post(self, request):
        s = CodeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(StaffSerializer(authn.mfa_verify(request, s.validated_data["code"])).data)


class LogoutView(PlatformViewMixin, APIView):
    platform_permission = ANY_STAFF

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        authn.sign_out(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(PlatformViewMixin, APIView):
    platform_permission = ANY_STAFF

    @extend_schema(responses=StaffSerializer)
    def get(self, request):
        return Response(StaffSerializer(request.staff).data)


# --- staff -------------------------------------------------------------------------------------------------

class StaffViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                   viewsets.GenericViewSet):
    platform_permission_map = {"list": "staff.manage", "retrieve": "staff.manage", "create": "staff.manage",
                               "partial_update": "staff.manage", "reset_mfa": "staff.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]
    queryset = PlatformStaff.objects.select_related("user")
    serializer_class = StaffSerializer
    filterset_fields = ["role", "is_active"]

    @extend_schema(request=StaffCreateSerializer, responses={201: StaffSerializer})
    def create(self, request, *args, **kwargs):
        s = StaffCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        staff = services.create_staff(actor=request.staff, **s.validated_data)
        return Response(StaffSerializer(staff).data, status=201)

    @extend_schema(request=StaffUpdateSerializer, responses=StaffSerializer)
    def partial_update(self, request, *args, **kwargs):
        s = StaffUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(StaffSerializer(services.update_staff(self.get_object(), actor=request.staff,
                                                              data=s.validated_data)).data)

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=["post"], url_path="reset-mfa")
    def reset_mfa(self, request, pk=None):
        return Response(StaffSerializer(services.reset_staff_mfa(self.get_object(), actor=request.staff)).data)


# --- companies (metadata only) ---------------------------------------------------------------------------------

class CompanyViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    platform_permission_map = {"list": "companies.view", "retrieve": "companies.view",
                               "suspend": "companies.manage", "activate": "companies.manage"}
    filterset_fields = ["status"]
    search_fields = ["name", "slug", "email"]
    ordering_fields = ["name", "created_at", "member_count"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return (Company.objects.select_related("subscription__plan")
                .annotate(member_count=Count("memberships", filter=Q(memberships__status="active"))))

    def get_serializer_class(self):
        return CompanyDetailSerializer if self.action == "retrieve" else CompanyListSerializer

    def retrieve(self, request, *args, **kwargs):
        company = self.get_object()
        data = CompanyDetailSerializer(company).data
        memberships = Membership.objects.filter(company=company).values("status").annotate(n=Count("id"))
        data["members_by_status"] = {m["status"]: m["n"] for m in memberships}
        data["usage"] = {**subscription_services.usage(company),
                         "complaints": Complaint.objects.for_company(company).count(),
                         "eight_d_reports": EightDReport.objects.for_company(company).count(),
                         "tickets": Ticket.objects.for_company(company).count()}
        sub = entitlements.subscription_of(company)
        data["subscription"] = PlatformSubscriptionSerializer(sub).data if sub else None
        return Response(data)

    @extend_schema(request=ReasonSerializer, responses=CompanyListSerializer)
    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        company = services.suspend_company(self.get_object(), staff=request.staff, reason=s.validated_data["reason"])
        return Response(CompanyListSerializer(self.get_queryset().get(pk=company.pk)).data)

    @extend_schema(request=ReasonSerializer, responses=CompanyListSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        company = services.activate_company(self.get_object(), staff=request.staff, reason=s.validated_data["reason"])
        return Response(CompanyListSerializer(self.get_queryset().get(pk=company.pk)).data)


# --- plans and subscriptions -------------------------------------------------------------------------------------

class PlanViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                  viewsets.GenericViewSet):
    """No delete: deactivate a plan instead, so subscribers and history stay intact."""

    platform_permission_map = {"list": "subscriptions.view", "retrieve": "subscriptions.view",
                               "create": "plans.manage", "partial_update": "plans.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]
    queryset = Plan.objects.all()
    serializer_class = PlanSerializer
    filterset_fields = ["is_active"]

    def perform_create(self, serializer):
        plan = serializer.save()
        from . import audit

        audit.log(staff=self.request.staff, action="plan.created", target_type="plan", target_id=plan.pk, label=plan.code)

    def partial_update(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        from . import audit

        plan = serializer.save()
        audit.log(staff=self.request.staff, action="plan.updated", target_type="plan", target_id=plan.pk, label=plan.code,
                  changes={k: str(v) for k, v in serializer.validated_data.items()})
        return Response(serializer.data)


class ChangePlanSerializer(drf_serializers.Serializer):
    plan = drf_serializers.SlugRelatedField(slug_field="code", queryset=Plan.objects.all())
    note = drf_serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class SetStatusSerializer(drf_serializers.Serializer):
    status = drf_serializers.ChoiceField(choices=Subscription.Status.choices)
    current_period_end = drf_serializers.DateTimeField(required=False, allow_null=True)
    note = drf_serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ExtendTrialSerializer(drf_serializers.Serializer):
    days = drf_serializers.IntegerField()
    note = drf_serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class TermsSerializer(drf_serializers.Serializer):
    current_period_end = drf_serializers.DateTimeField(required=False, allow_null=True)
    grace_days = drf_serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=365)
    overrides = drf_serializers.JSONField(required=False)
    notes = drf_serializers.CharField(required=False, allow_blank=True)
    billing_provider = drf_serializers.CharField(max_length=40, required=False, allow_blank=True)
    external_customer_id = drf_serializers.CharField(max_length=120, required=False, allow_blank=True)


class SubscriptionViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    platform_permission_map = {"list": "subscriptions.view", "retrieve": "subscriptions.view",
                               "events": "subscriptions.view", "change_plan": "subscriptions.manage",
                               "set_status": "subscriptions.manage", "extend_trial": "subscriptions.manage",
                               "terms": "subscriptions.manage"}
    serializer_class = PlatformSubscriptionSerializer
    filterset_fields = ["status", "company"]
    search_fields = ["company__name", "company__slug"]
    ordering_fields = ["created_at", "trial_ends_at", "current_period_end"]

    def get_queryset(self):
        return Subscription.objects.select_related("company", "plan").order_by("-created_at", "-id")

    def _done(self, sub, staff, action_name, **changes):
        from . import audit

        audit.log(staff=staff, action=f"subscription.{action_name}", company=sub.company, target_type="subscription",
                  target_id=sub.pk, label=sub.company.name, changes=changes)
        sub.refresh_from_db()
        return Response(PlatformSubscriptionSerializer(sub).data)

    @extend_schema(request=ChangePlanSerializer, responses=PlatformSubscriptionSerializer)
    @action(detail=True, methods=["post"], url_path="change-plan")
    def change_plan(self, request, pk=None):
        s = ChangePlanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sub = subscription_services.change_plan(self.get_object(), s.validated_data["plan"], staff=request.staff,
                                                note=s.validated_data["note"])
        return self._done(sub, request.staff, "plan_changed", plan=sub.plan.code)

    @extend_schema(request=SetStatusSerializer, responses=PlatformSubscriptionSerializer)
    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        s = SetStatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        sub = subscription_services.set_status(self.get_object(), d["status"], staff=request.staff, note=d["note"],
                                               period_end=d.get("current_period_end"))
        return self._done(sub, request.staff, "status_changed", status=d["status"])

    @extend_schema(request=ExtendTrialSerializer, responses=PlatformSubscriptionSerializer)
    @action(detail=True, methods=["post"], url_path="extend-trial")
    def extend_trial(self, request, pk=None):
        s = ExtendTrialSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sub = subscription_services.extend_trial(self.get_object(), days=s.validated_data["days"], staff=request.staff,
                                                 note=s.validated_data["note"])
        return self._done(sub, request.staff, "trial_extended", days=s.validated_data["days"])

    @extend_schema(request=TermsSerializer, responses=PlatformSubscriptionSerializer)
    @action(detail=True, methods=["patch"])
    def terms(self, request, pk=None):
        s = TermsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sub = subscription_services.update_terms(self.get_object(), staff=request.staff, data=s.validated_data)
        return self._done(sub, request.staff, "terms_updated", fields=sorted(s.validated_data))

    @extend_schema(responses=SubscriptionEventSerializer(many=True))
    @action(detail=True, methods=["get"])
    def events(self, request, pk=None):
        return Response(SubscriptionEventSerializer(self.get_object().events.all()[:200], many=True).data)


# --- support access grants -----------------------------------------------------------------------------------------

class GrantViewSet(PlatformViewMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Superadmins see every grant; everyone else sees their own."""

    platform_permission_map = {"list": "grants.request", "retrieve": "grants.request", "create": "grants.request",
                               "revoke": "grants.request", "emergency": "grants.emergency",
                               "review": "grants.emergency"}
    serializer_class = SupportGrantSerializer
    filterset_fields = ["company", "emergency"]
    ordering_fields = ["requested_at", "expires_at"]

    def get_queryset(self):
        qs = SupportAccessGrant.objects.select_related("company", "staff__user", "ticket", "approved_by")
        staff = self.request.staff
        return qs if staff.role == "superadmin" else qs.filter(staff=staff)

    @extend_schema(request=GrantRequestSerializer, responses={201: SupportGrantSerializer})
    def create(self, request):
        s = GrantRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        ticket = None
        if d.get("ticket"):
            ticket = Ticket.objects.filter(pk=d["ticket"]).first()
            if ticket is None:
                raise ValidationError({"ticket": "Unknown ticket."})
        grant = services.request_grant(staff=request.staff, company=d["company"], reason=d["reason"],
                                       duration_hours=d["duration_hours"], ticket=ticket)
        return Response(SupportGrantSerializer(grant).data, status=201)

    @extend_schema(request=EmergencyGrantSerializer, responses={201: SupportGrantSerializer})
    @action(detail=False, methods=["post"])
    def emergency(self, request):
        s = EmergencyGrantSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        grant = services.emergency_grant(staff=request.staff, company=d["company"], reason=d["reason"],
                                         duration_hours=d["duration_hours"])
        return Response(SupportGrantSerializer(grant).data, status=201)

    @extend_schema(request=None, responses=SupportGrantSerializer)
    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        return Response(SupportGrantSerializer(services.review_emergency(self.get_object(), staff=request.staff)).data)

    @extend_schema(request=None, responses=SupportGrantSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        return Response(SupportGrantSerializer(services.revoke_grant(self.get_object(), staff=request.staff)).data)


# --- company data, only under an active grant -----------------------------------------------------------------------

class _GrantedData(PlatformViewMixin, viewsets.ReadOnlyModelViewSet):
    """Reads one company's records. Requires an ACTIVE grant held by the caller; every read is logged."""

    platform_permission_map = {"list": "grants.access", "retrieve": "grants.access"}
    filter_backends: list = []
    what = ""
    target_type = ""

    def _grant(self):
        company = Company.objects.filter(pk=self.kwargs["company_id"]).first()
        if company is None:
            raise NotFound
        self.company = company
        return services.require_active_grant(self.request.staff, company)

    def list(self, request, *args, **kwargs):
        grant = self._grant()
        response = super().list(request, *args, **kwargs)
        services.record_access(grant, staff=request.staff, what=f"{self.what}.list")
        return response

    def retrieve(self, request, *args, **kwargs):
        grant = self._grant()
        obj = self.get_object()
        services.record_access(grant, staff=request.staff, what=f"{self.what}.detail", target_type=self.target_type,
                               target_id=obj.pk, label=getattr(obj, "number", ""))
        return Response(self.get_serializer(obj).data)


class GrantedComplaintViewSet(_GrantedData):
    what, target_type = "complaints", "complaint"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Complaint.objects.none()
        company = Company.objects.filter(pk=self.kwargs["company_id"]).first()
        return (Complaint.objects.for_company(company) if company else Complaint.objects.none()
                ).select_related("customer", "status", "owner__user").order_by("-created_at")

    def get_serializer_class(self):
        from .data_serializers import ComplaintDetail, ComplaintRow

        return ComplaintDetail if self.action == "retrieve" else ComplaintRow


class GrantedEightDViewSet(_GrantedData):
    what, target_type = "eight_d_reports", "eight_d_report"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return EightDReport.objects.none()
        company = Company.objects.filter(pk=self.kwargs["company_id"]).first()
        return (EightDReport.objects.for_company(company) if company else EightDReport.objects.none()
                ).select_related("complaint").order_by("-created_at")

    def get_serializer_class(self):
        from .data_serializers import EightDDetail, EightDRow

        return EightDDetail if self.action == "retrieve" else EightDRow


# --- analytics and audit ---------------------------------------------------------------------------------------------

class AnalyticsOverviewView(PlatformViewMixin, APIView):
    """Aggregated metadata only: counts and sums, never record content."""

    platform_permission = "analytics.view"

    @extend_schema(responses={200: OpenApiResponse(description="Platform-wide counts")})
    def get(self, request):
        now = timezone.now()
        companies = dict(Company.objects.values_list("status").annotate(n=Count("id")))
        subs = Subscription.objects.select_related("plan")
        by_status, mrr = {}, Decimal("0")
        for sub in subs:
            eff = entitlements.effective_status(sub, now)
            by_status[eff] = by_status.get(eff, 0) + 1
            if eff in ("active", "past_due"):
                mrr += sub.plan.price if sub.plan.interval == "month" else sub.plan.price / 12
        growth = (Company.objects.filter(created_at__gte=now - timedelta(days=365))
                  .annotate(month=TruncMonth("created_at")).values("month").annotate(n=Count("id")).order_by("month"))
        tickets = dict(Ticket.objects.values_list("status").annotate(n=Count("id")))
        return Response({
            "companies": {"total": sum(companies.values()), "by_status": companies},
            "growth": [{"month": g["month"].date().isoformat(), "new_companies": g["n"]} for g in growth],
            "subscriptions": {"by_status": by_status, "monthly_recurring_revenue": str(mrr.quantize(Decimal("0.01"))),
                              "trials_ending_7d": subs.filter(status="trialing", trial_ends_at__gte=now,
                                                              trial_ends_at__lte=now + timedelta(days=7)).count()},
            "usage": {"active_members": Membership.objects.filter(status="active").count(),
                      "complaints": Complaint.objects.filter(deleted_at__isnull=True).count(),
                      "eight_d_reports": EightDReport.objects.filter(deleted_at__isnull=True).count(),
                      "storage_bytes": Attachment.objects.filter(deleted_at__isnull=True).aggregate(n=Sum("size"))["n"] or 0},
            "support": {"by_status": tickets,
                        "open": sum(n for s, n in tickets.items() if s not in ("resolved", "closed")),
                        "unassigned": Ticket.objects.exclude(status__in=["resolved", "closed"]).filter(assigned_agent__isnull=True).count()},
            "pending_emergency_reviews": SupportAccessGrant.objects.filter(emergency=True, reviewed_at__isnull=True).count(),
        })


class AuditLogViewSet(PlatformViewMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    platform_permission_map = {"list": "audit.view"}
    serializer_class = PlatformAuditSerializer
    filterset_fields = ["action", "company", "actor_staff_id"]
    search_fields = ["actor_name", "target_label", "action"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        return PlatformAuditLog.objects.all()

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        names = dict(Company.objects.filter(pk__in={r.company_id for r in page if r.company_id}).values_list("pk", "name"))
        for r in page:
            r._company_name = names.get(r.company_id)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
