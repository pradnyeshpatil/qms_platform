"""Support tickets: the customer side (a company's members) and the agent side (platform staff).

Linking a ticket to a complaint / 8D report only stores a pointer: it never grants an agent access to that record
(they need a SupportAccessGrant, see platform_admin).
"""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.attachments.validators import validate_upload
from apps.audit import services as company_audit
from apps.core import targets
from apps.core.services import next_sequence_value
from apps.notifications.services import membership_of, notify
from apps.platform_admin import audit as platform_audit
from apps.subscriptions import entitlements

from .models import Ticket, TicketAttachment, TicketMessage

S, V = Ticket.Status, TicketMessage.Visibility
MAX_FILES = 5
OPEN_STATES = (S.OPEN, S.IN_PROGRESS, S.WAITING_CUSTOMER, S.WAITING_SUPPORT)


def _touch(ticket, *fields):
    ticket.last_activity_at = timezone.now()
    ticket.save(update_fields=["last_activity_at", "updated_at", *fields])


def _attach(ticket, message, files):
    files = list(files or [])
    if len(files) > MAX_FILES:
        raise ValidationError({"files": f"At most {MAX_FILES} files per message."})
    for f in files:
        name, content_type = validate_upload(f, max_bytes=entitlements.max_file_bytes(ticket.company))
        TicketAttachment.objects.create(ticket=ticket, message=message, file=f, original_name=name,
                                        content_type=content_type, size=f.size)


# --- customer side -----------------------------------------------------------------------------------------

@transaction.atomic
def create_ticket(*, company, membership, subject, description, category="question", priority="normal",
                  related_type="", related_id=None, files=None) -> Ticket:
    related = {}
    if related_type:
        obj = targets.resolve_target(company, membership, related_type, related_id)  # must exist and be visible to them
        related = {"related_target_type": related_type, "related_target_id": obj.pk,
                   "related_label": targets.target_label(obj)}
    year = timezone.now().year
    ticket = Ticket.objects.create(
        company=company, created_by=membership.user, subject=subject, category=category, priority=priority,
        number=f"TCK-{year}-{next_sequence_value(company, 'ticket', year):05d}", **related,
    )
    message = TicketMessage.objects.create(ticket=ticket, author_user=membership.user, author_name=membership.display_name,
                                           body=description)
    _attach(ticket, message, files)
    company_audit.log(company=company, user=membership.user, action="ticket.created", target_type="support_ticket",
                      target_id=ticket.pk, label=ticket.number, changes={"subject": subject})
    return ticket


@transaction.atomic
def customer_reply(ticket: Ticket, *, membership, body, files=None) -> TicketMessage:
    if ticket.status == S.CLOSED:
        raise ValidationError({"detail": "This ticket is closed. Open a new ticket."})
    message = TicketMessage.objects.create(ticket=ticket, author_user=membership.user, author_name=membership.display_name,
                                           body=body)
    _attach(ticket, message, files)
    ticket.status = S.WAITING_SUPPORT
    ticket.resolved_at = None
    _touch(ticket, "status", "resolved_at")
    return message


@transaction.atomic
def customer_close(ticket: Ticket, *, user) -> Ticket:
    if ticket.status == S.CLOSED:
        return ticket
    ticket.status, ticket.closed_at = S.CLOSED, timezone.now()
    _touch(ticket, "status", "closed_at")
    company_audit.log(company=ticket.company, user=user, action="ticket.closed", target_type="support_ticket",
                      target_id=ticket.pk, label=ticket.number)
    return ticket


def public_messages(ticket):
    """What a customer may see. The only place customer-facing code reads messages from."""
    return ticket.messages.filter(visibility=V.PUBLIC).prefetch_related("attachments")


# --- agent side --------------------------------------------------------------------------------------------

def _agent_log(staff, ticket, action, **changes):
    platform_audit.log(staff=staff, action=action, company=ticket.company, target_type="support_ticket",
                       target_id=ticket.pk, label=ticket.number, changes=changes)


@transaction.atomic
def agent_reply(ticket: Ticket, *, staff, body, visibility="public", status=None, files=None) -> TicketMessage:
    if visibility not in V.values:
        raise ValidationError({"visibility": "Use public or internal."})
    if ticket.status == S.CLOSED:
        raise ValidationError({"detail": "The ticket is closed."})
    message = TicketMessage.objects.create(ticket=ticket, visibility=visibility, author_staff=staff,
                                           author_name=staff.display_name, is_staff_message=True, body=body)
    _attach(ticket, message, files)
    if visibility == V.PUBLIC:
        if ticket.assigned_agent_id is None:
            ticket.assigned_agent = staff
        new_status = status or S.WAITING_CUSTOMER
        _apply_status(ticket, new_status)
        creator = membership_of(ticket.company, ticket.created_by)
        notify(company=ticket.company, recipients=[creator], type="support_reply", title=f"Support replied: {ticket.number}",
               body=body[:300], target_type="support_ticket", target_id=ticket.pk, target_label_=ticket.subject)
    elif status:
        _apply_status(ticket, status)
    _touch(ticket, "status", "assigned_agent", "resolved_at", "closed_at")
    _agent_log(staff, ticket, "ticket.replied", visibility=visibility)
    return message


def _apply_status(ticket, status):
    if status not in S.values:
        raise ValidationError({"status": "Unknown status."})
    ticket.status = status
    ticket.resolved_at = timezone.now() if status == S.RESOLVED else None
    ticket.closed_at = timezone.now() if status == S.CLOSED else None


@transaction.atomic
def agent_set_status(ticket: Ticket, *, staff, status) -> Ticket:
    old = ticket.status
    _apply_status(ticket, status)
    _touch(ticket, "status", "resolved_at", "closed_at")
    _agent_log(staff, ticket, "ticket.status_changed", **{"from": old, "to": status})
    if status in (S.RESOLVED, S.CLOSED):
        notify(company=ticket.company, recipients=[membership_of(ticket.company, ticket.created_by)], type="support_reply",
               title=f"Ticket {ticket.number} {S(status).label.lower()}", target_type="support_ticket",
               target_id=ticket.pk, target_label_=ticket.subject)
    return ticket


@transaction.atomic
def agent_set_priority(ticket: Ticket, *, staff, priority) -> Ticket:
    if priority not in Ticket.Priority.values:
        raise ValidationError({"priority": "Unknown priority."})
    old, ticket.priority = ticket.priority, priority
    _touch(ticket, "priority")
    _agent_log(staff, ticket, "ticket.priority_changed", **{"from": old, "to": priority})
    return ticket


@transaction.atomic
def assign(ticket: Ticket, *, staff, agent) -> Ticket:
    if agent is not None and (not agent.is_active or agent.role not in ("support_agent", "superadmin")):
        raise ValidationError({"agent": "Only active support agents or superadmins can be assigned."})
    ticket.assigned_agent = agent
    if agent is not None and ticket.status == S.OPEN:
        ticket.status = S.IN_PROGRESS
    _touch(ticket, "assigned_agent", "status")
    _agent_log(staff, ticket, "ticket.assigned", agent=agent.display_name if agent else None)
    return ticket


@transaction.atomic
def escalate(ticket: Ticket, *, staff, reason="") -> Ticket:
    ticket.escalated_at = timezone.now()
    ticket.priority = Ticket.Priority.URGENT
    _touch(ticket, "escalated_at", "priority")
    _agent_log(staff, ticket, "ticket.escalated", reason=reason)
    return ticket
