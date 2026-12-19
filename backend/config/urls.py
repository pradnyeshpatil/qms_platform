from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core.views import HealthView
from apps.sharing import views as share_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/v1/health/", HealthView.as_view()),
    path("api/v1/auth/social/", include("apps.social_auth.urls")),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/auth/", include("apps.employees.urls")),
    path("api/v1/platform/", include("apps.platform_admin.urls")),
    path("api/v1/public/share/<str:token>/", share_views.PublicShareMetaView.as_view()),
    path("api/v1/public/share/<str:token>/unlock/", share_views.PublicShareUnlockView.as_view()),
    path("api/v1/public/share/<str:token>/report/", share_views.PublicShareReportView.as_view()),
    path("api/v1/public/share/<str:token>/pdf/", share_views.PublicSharePdfView.as_view()),
    path("api/v1/c/<slug:company_slug>/", include("config.tenant_urls")),
]
