from django.urls import path

from apps.tenants.views import RegisterView

from .views import (
    ChangePasswordView, CsrfView, LoginView, LogoutView, MeView, PasswordResetConfirmView, PasswordResetRequestView,
    SendVerificationView, VerifyEmailView,
)

urlpatterns = [
    path("csrf/", CsrfView.as_view()),
    path("register/", RegisterView.as_view()),
    path("login/", LoginView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("me/", MeView.as_view()),
    path("change-password/", ChangePasswordView.as_view()),
    path("send-verification/", SendVerificationView.as_view()),
    path("verify-email/", VerifyEmailView.as_view()),
    path("password-reset/", PasswordResetRequestView.as_view()),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view()),
]
