"""Mounted at /api/v1/platform/."""
from django.urls import path
from rest_framework.routers import DefaultRouter


from . import views
from .support_views import PlatformTicketViewSet

router = DefaultRouter()
router.include_root_view = False
router.register("staff", views.StaffViewSet, basename="platform-staff")
router.register("companies", views.CompanyViewSet, basename="platform-company")
router.register("plans", views.PlanViewSet, basename="platform-plan")
router.register("subscriptions", views.SubscriptionViewSet, basename="platform-subscription")
router.register("access-grants", views.GrantViewSet, basename="platform-grant")
router.register("support/tickets", PlatformTicketViewSet, basename="platform-ticket")
router.register("audit-log", views.AuditLogViewSet, basename="platform-audit-log")

urlpatterns = [
    path("auth/login/", views.LoginView.as_view()),
    path("auth/mfa/setup/", views.MfaSetupStartView.as_view()),
    path("auth/mfa/setup/confirm/", views.MfaSetupConfirmView.as_view()),
    path("auth/mfa/verify/", views.MfaVerifyView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/me/", views.MeView.as_view()),
    path("analytics/overview/", views.AnalyticsOverviewView.as_view()),
    path("company-data/<uuid:company_id>/complaints/", views.GrantedComplaintViewSet.as_view({"get": "list"})),
    path("company-data/<uuid:company_id>/complaints/<uuid:pk>/", views.GrantedComplaintViewSet.as_view({"get": "retrieve"})),
    path("company-data/<uuid:company_id>/eight-d-reports/", views.GrantedEightDViewSet.as_view({"get": "list"})),
    path("company-data/<uuid:company_id>/eight-d-reports/<uuid:pk>/", views.GrantedEightDViewSet.as_view({"get": "retrieve"})),
    *router.urls,
]
