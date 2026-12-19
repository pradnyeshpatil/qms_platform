"""Settings, environment-driven. Split into base/dev/prod later (see PROJECT_SPEC §22)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Minimal .env loader (KEY=VALUE lines); real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #", 1)[0].strip().strip("\"'")  # drop trailing inline comment
        os.environ.setdefault(key.strip(), value)


_load_dotenv(BASE_DIR.parent / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_list(name, default=""):
    return [v.strip() for v in env(name, default).split(",") if v.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-change-me")
DEBUG = env("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend,testserver")
CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://localhost:8000"
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.rbac",
    "apps.tenants",
    "apps.employees",
    "apps.customers",
    "apps.complaints",
    "apps.custom_fields",
    "apps.eight_d_reports",
    "apps.tasks",
    "apps.audit",
    "apps.comments",
    "apps.attachments",
    "apps.notifications",
    "apps.sharing",
    "apps.subscriptions",
    "apps.platform_admin",
    "apps.support",
    "apps.social_auth",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.context.RequestContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "qms"),
        "USER": env("POSTGRES_USER", "qms"),
        "PASSWORD": env("POSTGRES_PASSWORD", "qms"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.EmailBackend",
    "apps.accounts.backends.WorkspaceUsernameBackend",
]
# Email is nullable-unique (partial index), so Django warns; that is intentional.
SILENCED_SYSTEM_CHECKS = ["auth.W004"]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Session cookie + CSRF (SPA is same-origin via proxy). Set SECURE flags in prod.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env("DJANGO_SECURE_COOKIES", "0") == "1"
CSRF_COOKIE_HTTPONLY = False  # SPA must read it to send X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {
        "public_share": env("THROTTLE_PUBLIC_SHARE", "60/min"),
        "public_unlock": env("THROTTLE_PUBLIC_UNLOCK", "10/min"),
        "account_email": env("THROTTLE_ACCOUNT_EMAIL", "5/hour"),
        "platform_auth": env("THROTTLE_PLATFORM_AUTH", "20/min"),
        "social_auth": env("THROTTLE_SOCIAL_AUTH", "30/min"),
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "QMS Platform API",
    "DESCRIPTION": "Multi-tenant QMS: auth, RBAC, employees, customers, complaints.",
    "VERSION": "0.2.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# Onboarding / email. Dev default prints emails to the console; set SMTP vars in production.
EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "25"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env("EMAIL_USE_TLS", "0") == "1"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "QMS Platform <no-reply@qms.local>")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:5173")  # base of links in emails
INVITATION_TTL_DAYS = int(env("INVITATION_TTL_DAYS", "7"))
TRIAL_DAYS = int(env("TRIAL_DAYS", "14"))

# Attachments (PROJECT_SPEC §13). Local disk in dev; point STORAGES["default"] at S3/MinIO (django-storages) in prod.
MEDIA_ROOT = env("ATTACHMENT_ROOT", str(BASE_DIR / "media"))
FILE_UPLOAD_PERMISSIONS = 0o640
# ATTACHMENT_STORAGE=s3 stores files in S3 / MinIO (pip install -r requirements-s3.txt) and serves downloads through
# short-lived presigned URLs issued after the permission check. Default "local" = MEDIA_ROOT on disk.
ATTACHMENT_STORAGE = env("ATTACHMENT_STORAGE", "local")
ATTACHMENT_URL_TTL_SECONDS = int(env("ATTACHMENT_URL_TTL_SECONDS", "60"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if ATTACHMENT_STORAGE == "s3":
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("S3_BUCKET", "qms-attachments"),
            "endpoint_url": env("S3_ENDPOINT_URL") or None,  # set for MinIO
            "access_key": env("S3_ACCESS_KEY"),
            "secret_key": env("S3_SECRET_KEY"),
            "region_name": env("S3_REGION", "us-east-1"),
            "signature_version": "s3v4",
            "addressing_style": env("S3_ADDRESSING_STYLE", "path"),
            "querystring_auth": True,
            "default_acl": None,  # private objects
            "file_overwrite": False,
        },
    }
ATTACHMENT_MAX_BYTES = int(env("ATTACHMENT_MAX_BYTES", str(25 * 1024 * 1024)))
ATTACHMENT_COMPANY_QUOTA_BYTES = int(env("ATTACHMENT_COMPANY_QUOTA_BYTES", str(5 * 1024 * 1024 * 1024)))
# Closing a complaint with unfinished 8D reports / tasks: warn (False) or refuse (True). Per-company switch in Phase 5.
EIGHT_D_BLOCKS_COMPLAINT_CLOSURE = env("EIGHT_D_BLOCKS_COMPLAINT_CLOSURE", "false").lower() == "true"
TASKS_BLOCK_COMPLAINT_CLOSURE = env("TASKS_BLOCK_COMPLAINT_CLOSURE", "false").lower() == "true"
EXPORT_XLSX_MAX_ROWS = int(env("EXPORT_XLSX_MAX_ROWS", "20000"))
COMMENT_EDIT_WINDOW_MINUTES = int(env("COMMENT_EDIT_WINDOW_MINUTES", "15"))

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Background jobs (PROJECT_SPEC §12). Redis broker; tasks are idempotent and carry ids, never objects.
CELERY_BROKER_URL = env("REDIS_URL", "redis://localhost:6379/0")
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER", "0") == "1"  # tests force this on
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_ACKS_LATE = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE = "UTC"
CELERY_BEAT_SCHEDULE = {
    "reminder-scan": {"task": "apps.notifications.tasks.scan_all_companies", "schedule": 3600.0},  # hourly
    "expire-subscriptions": {"task": "apps.subscriptions.tasks.expire_subscriptions", "schedule": 3600.0},
}
REMINDER_HOUR_LOCAL = int(env("REMINDER_HOUR_LOCAL", "7"))  # no reminders before this hour in the company's time zone

# Customer share links (PROJECT_SPEC §15).
SHARE_LINK_DEFAULT_DAYS = int(env("SHARE_LINK_DEFAULT_DAYS", "14"))
SHARE_LINK_MAX_DAYS = int(env("SHARE_LINK_MAX_DAYS", "90"))
SHARE_PASSWORD_MAX_FAILURES = int(env("SHARE_PASSWORD_MAX_FAILURES", "5"))  # per link, within the window below
SHARE_PASSWORD_LOCK_MINUTES = int(env("SHARE_PASSWORD_LOCK_MINUTES", "15"))
SHARE_ACCESS_TOKEN_SECONDS = int(env("SHARE_ACCESS_TOKEN_SECONDS", str(30 * 60)))
EMAIL_VERIFICATION_TTL_HOURS = int(env("EMAIL_VERIFICATION_TTL_HOURS", "72"))
PASSWORD_RESET_TIMEOUT = int(env("PASSWORD_RESET_TIMEOUT", str(2 * 60 * 60)))  # seconds

# Subscriptions (PROJECT_SPEC §18): after a trial / period ends the workspace gets this many days of normal use, then
# turns read-only. Data is never deleted. Per-subscription override: Subscription.grace_days.
SUBSCRIPTION_GRACE_DAYS = int(env("SUBSCRIPTION_GRACE_DAYS", "7"))

# Platform administration (PROJECT_SPEC §16). Staff sign in on their own route with mandatory TOTP.
PLATFORM_IP_ALLOWLIST = env_list("PLATFORM_IP_ALLOWLIST", "")  # IPs / CIDRs; empty = any. Per-staff lists are added on top.
# Authenticator-app second step for platform staff. Off while the product is being built; set PLATFORM_MFA_REQUIRED=1 before
# real customers use it. Accounts that already enrolled an authenticator keep being asked for their code either way.
PLATFORM_MFA_REQUIRED = env("PLATFORM_MFA_REQUIRED", "0").lower() in ("1", "true", "yes")
PLATFORM_MFA_KEY = env("PLATFORM_MFA_KEY", "")  # encrypts TOTP secrets at rest; falls back to DJANGO_SECRET_KEY
PLATFORM_SESSION_IDLE_MINUTES = int(env("PLATFORM_SESSION_IDLE_MINUTES", "30"))
PLATFORM_SESSION_ABSOLUTE_HOURS = int(env("PLATFORM_SESSION_ABSOLUTE_HOURS", "8"))
PLATFORM_LOGIN_MAX_FAILURES = int(env("PLATFORM_LOGIN_MAX_FAILURES", "5"))
PLATFORM_LOGIN_LOCK_MINUTES = int(env("PLATFORM_LOGIN_LOCK_MINUTES", "15"))
PLATFORM_GRANT_MAX_HOURS = int(env("PLATFORM_GRANT_MAX_HOURS", "24"))  # longest support-access grant

# --- Social sign-in (Google). A provider is offered only when its credentials are set. ----------------------------
# The redirect URI registered with each provider is  {SOCIAL_REDIRECT_BASE}/api/v1/auth/social/<provider>/callback/
SOCIAL_REDIRECT_BASE = env("SOCIAL_REDIRECT_BASE", FRONTEND_URL)  # the browser-facing origin (the Vite proxy forwards /api in dev)
GOOGLE_OAUTH_CLIENT_ID = env("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = env("GOOGLE_OAUTH_CLIENT_SECRET", "")
