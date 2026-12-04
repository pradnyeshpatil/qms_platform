from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from . import services
from .serializers import (
    ChangePasswordSerializer, EmailTokenSerializer, LoginSerializer, MeSerializer, PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
)


class CsrfOnlySessionAuthentication(SessionAuthentication):
    """For anonymous POST endpoints (login/register): enforce CSRF, authenticate nobody."""

    def authenticate(self, request):
        self.enforce_csrf(request)
        return None


class OptionalSessionAuthentication(SessionAuthentication):
    """CSRF always enforced; the session user is used when present, anonymous is allowed."""

    def authenticate(self, request):
        self.enforce_csrf(request)
        user = getattr(request._request, "user", None)
        if user is None or not user.is_authenticated or not user.is_active:
            return None
        return (user, None)


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(APIView):
    authz_exempt = "public: issues the CSRF cookie"
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: OpenApiResponse(description="Sets the csrftoken cookie")})
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    authz_exempt = "public: authentication endpoint"
    permission_classes = [AllowAny]
    authentication_classes = [CsrfOnlySessionAuthentication]

    @extend_schema(request=LoginSerializer, responses=MeSerializer)
    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d.get("email"):
            user = authenticate(request, email=d["email"], password=d["password"])
        else:
            user = authenticate(request, workspace=d["workspace"], username=d["username"], password=d["password"])
        if user is None:  # generic message: no user enumeration
            return Response({"detail": "Invalid credentials."}, status=status.HTTP_400_BAD_REQUEST)
        login(request, user)
        return Response(MeSerializer(user).data)


class LogoutView(APIView):
    authz_exempt = "any authenticated user may end their own session"
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    authz_exempt = "any authenticated user may read their own profile"
    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)


class ChangePasswordView(APIView):
    authz_exempt = "any authenticated user may change their own password"

    @extend_schema(request=ChangePasswordSerializer, responses={200: MeSerializer})
    def post(self, request):
        s = ChangePasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.change_password(
            request.user, current_password=s.validated_data["current_password"],
            new_password=s.validated_data["new_password"],
        )
        update_session_auth_hash(request, request.user)  # keep this session, drop nothing else
        return Response(MeSerializer(request.user).data)


class AccountEmailAnonThrottle(AnonRateThrottle):
    scope = "account_email"


class AccountEmailUserThrottle(UserRateThrottle):
    scope = "account_email"


class SendVerificationView(APIView):
    authz_exempt = "any authenticated user may ask for a verification email for their own address"
    throttle_classes = [AccountEmailUserThrottle]

    @extend_schema(request=None, responses={200: OpenApiResponse(description="{sent: bool}")})
    def post(self, request):
        return Response({"sent": services.send_verification_email(request.user)})


class VerifyEmailView(APIView):
    authz_exempt = "public: the signed link in the email is the credential"
    permission_classes = [AllowAny]
    authentication_classes = [CsrfOnlySessionAuthentication]

    @extend_schema(request=EmailTokenSerializer, responses={200: OpenApiResponse(description="{verified: true}")})
    def post(self, request):
        s = EmailTokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.verify_email(s.validated_data["token"])
        return Response({"verified": True})


class PasswordResetRequestView(APIView):
    authz_exempt = "public: self-service password reset"
    permission_classes = [AllowAny]
    authentication_classes = [CsrfOnlySessionAuthentication]
    throttle_classes = [AccountEmailAnonThrottle]

    @extend_schema(request=PasswordResetRequestSerializer, responses={200: OpenApiResponse(description="Always the same")})
    def post(self, request):
        s = PasswordResetRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.request_password_reset(s.validated_data["email"])
        return Response({"detail": "If that address has an account, a reset link is on its way."})


class PasswordResetConfirmView(APIView):
    authz_exempt = "public: the emailed token is the credential"
    permission_classes = [AllowAny]
    authentication_classes = [CsrfOnlySessionAuthentication]
    throttle_classes = [AccountEmailAnonThrottle]

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: OpenApiResponse(description="Password changed")})
    def post(self, request):
        s = PasswordResetConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.confirm_password_reset(**s.validated_data)
        return Response({"detail": "Password changed. You can sign in now."})
