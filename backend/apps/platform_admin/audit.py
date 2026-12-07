from apps.core.context import get_request_context

from .models import PlatformAuditLog


def log(*, staff=None, action, company=None, target_type="", target_id=None, label="", changes=None, actor_name=None):
    ctx = get_request_context()
    return PlatformAuditLog.objects.create(
        actor_staff_id=getattr(staff, "pk", None),
        actor_name=(actor_name if actor_name is not None else (staff.display_name if staff is not None else "")),
        action=action, company=company, target_type=target_type, target_id=target_id, target_label=label[:255],
        changes=changes or {}, ip_address=ctx.get("ip_address"), user_agent=ctx.get("user_agent", ""),
        request_id=ctx.get("request_id", ""),
    )
