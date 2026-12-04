import logging

from celery import Task as CeleryTask
from celery import shared_task
from django.core.mail import send_mail
from django.utils import timezone

from apps.tenants.models import Company

from .catalog import LINK_PATHS
from .models import Notification
from .reminders import scan_company

logger = logging.getLogger(__name__)


class DeadLetterTask(CeleryTask):
    """After the last retry, leave a durable error line (the dead-letter log) instead of failing silently."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        logger.error("celery task %s failed permanently: args=%s kwargs=%s error=%r", self.name, args, kwargs, exc)


def notification_link(n: Notification) -> str:
    from django.conf import settings

    base = f"{settings.FRONTEND_URL.rstrip('/')}/{n.company.slug}"
    template = LINK_PATHS.get(n.target_type)
    return f"{base}/{template.format(id=n.target_id)}" if template else base


@shared_task(base=DeadLetterTask, bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True,
             max_retries=5)
def send_notification_email(self, notification_id: str) -> None:
    """Idempotent: a notification is emailed at most once, however many times the task runs."""
    n = (Notification.objects.select_related("recipient__user", "company")
         .filter(pk=notification_id, emailed_at__isnull=True).first())
    if n is None or not n.recipient.user.email:
        return
    send_mail(
        subject=n.title,
        message=f"{n.body}\n\nOpen it: {notification_link(n)}\n\n(Change which emails you get under Notifications > Preferences.)",
        from_email=None, recipient_list=[n.recipient.user.email],
    )
    Notification.objects.filter(pk=n.pk, emailed_at__isnull=True).update(emailed_at=timezone.now())


@shared_task(base=DeadLetterTask, bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def scan_company_reminders(self, company_id: str) -> int:
    company = Company.objects.filter(pk=company_id).first()
    if company is None or company.status not in (Company.Status.TRIAL, Company.Status.ACTIVE):
        return 0
    return scan_company(company)


@shared_task(base=DeadLetterTask)
def scan_all_companies() -> int:
    """Beat entry point (hourly): fan out one scan per live company."""
    ids = Company.objects.filter(status__in=(Company.Status.TRIAL, Company.Status.ACTIVE)).values_list("id", flat=True)
    for cid in ids:
        scan_company_reminders.delay(str(cid))
    return len(ids)
