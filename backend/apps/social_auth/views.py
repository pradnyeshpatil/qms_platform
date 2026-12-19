from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import login
from django.http import HttpResponseRedirect
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import providers, services

BIND_COOKIE = "social_bind"


class SocialThrottle(AnonRateThrottle):
    scope = "social_auth"


class _Public(APIView):
    authz_exempt = "public: social sign-in is the authentication endpoint"
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [SocialThrottle]


class ProvidersView(_Public):
    @extend_schema(responses={200: OpenApiResponse(description="{google: bool}")})
    def get(self, request):
        return Response({p: providers.enabled(p) for p in providers.PROVIDERS})


class StartView(_Public):
    @extend_schema(parameters=[OpenApiParameter("intent", str), OpenApiParameter("token", str),
                               OpenApiParameter("company_name", str), OpenApiParameter("company_slug", str)],
                   responses={200: OpenApiResponse(description="{url}: send the browser there")})
    def get(self, request, provider):
        q = request.query_params
        try:
            url, bind = services.start(provider, q.get("intent", "login"), q)
        except services.SocialError as e:
            raise ValidationError({"detail": e.message, "code": e.code})
        response = Response({"url": url})
        response.set_cookie(BIND_COOKIE, bind, max_age=services.STATE_MAX_AGE, httponly=True, samesite="Lax",
                            secure=settings.SESSION_COOKIE_SECURE)
        return response


class CallbackView(_Public):
    """The provider sends the browser here (a GET). We always answer with a redirect
    back into the SPA: success -> `/`, failure -> the originating page with `?social_error=<code>`."""

    @extend_schema(responses={302: None})
    def get(self, request, provider):
        return self._handle(request, provider, request.query_params)

    def _handle(self, request, provider, data):
        flow = None
        try:
            if provider not in providers.PROVIDERS or not providers.enabled(provider):
                raise services.SocialError("provider_disabled", "This sign-in method is not available.")
            flow = services.read_state(data.get("state", ""), provider)
            services.check_binding(provider, flow, request.COOKIES.get(BIND_COOKIE))
            if data.get("error") or not data.get("code"):
                raise services.SocialError("cancelled", "Sign-in was cancelled.")
            try:
                ident = providers.fetch_identity(provider, data["code"], nonce=flow["n"], verifier=flow["v"])
            except providers.ProviderError as e:
                raise services.SocialError(e.code, e.message)
            user = services.resolve(ident, flow["i"], flow["x"])
        except services.SocialError as e:
            return self._redirect(services.error_path(flow["i"] if flow else "login", flow), error=e.code)
        login(request, user, backend="apps.accounts.backends.EmailBackend")
        return self._redirect("/")

    @staticmethod
    def _redirect(path: str, error: str | None = None):
        if error:
            path += ("&" if "?" in path else "?") + f"social_error={quote(error)}"
        response = HttpResponseRedirect(settings.FRONTEND_URL.rstrip("/") + path)
        response["Cache-Control"] = "no-store"
        response.delete_cookie(BIND_COOKIE)
        return response
