from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied


class EmailNotVerified(PermissionDenied):
    default_code = "email_not_verified"
    default_detail = "Verify your email address before sharing reports with customers."


class LinkExpired(APIException):
    status_code = status.HTTP_410_GONE
    default_code = "link_expired"
    default_detail = "This link has expired."


class LinkRevoked(APIException):
    status_code = status.HTTP_410_GONE
    default_code = "link_revoked"
    default_detail = "This link is no longer available."


class LinkLocked(APIException):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "link_locked"
    default_detail = "Too many wrong passwords. Try again later."


class PasswordRequired(APIException):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "password_required"
    default_detail = "Enter the password for this link."
