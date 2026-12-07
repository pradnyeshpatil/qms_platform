"""Notification types and reminder rule defaults. Code, not tenant data."""

TYPES: dict[str, str] = {
    "task_assigned": "A task is assigned to me",
    "task_unassigned": "A task is taken away from me",
    "task_completed": "A task I created is completed",
    "complaint_assigned": "I am made owner or assignee of a complaint",
    "section_assigned": "I am made owner of an 8D section",
    "approval_requested": "An 8D report is waiting for my approval",
    "approval_decided": "An 8D report I lead or requested is approved or rejected",
    "report_submitted": "An 8D report I lead is sent to the customer",
    "mentioned": "Someone mentions me in a comment",
    "share_viewed": "A customer opens a link I shared",
    "reminder": "Deadline reminders (due soon / overdue)",
    "support_reply": "Support replies to a ticket I opened",
    "support_access": "Platform support asks for, or uses, access to our data",
}

# rule key -> (target kind, "due_soon" | "overdue", default days, label)
REMINDER_RULES: dict[str, dict] = {
    "task_due_soon": {"kind": "task", "mode": "due_soon", "days": 2, "label": "Task due in N days"},
    "task_overdue": {"kind": "task", "mode": "overdue", "days": 1, "label": "Task overdue, repeat every N days"},
    "complaint_due_soon": {"kind": "complaint", "mode": "due_soon", "days": 3, "label": "Complaint due in N days"},
    "complaint_overdue": {"kind": "complaint", "mode": "overdue", "days": 2, "label": "Complaint overdue, repeat every N days"},
    "eight_d_due_soon": {"kind": "eight_d", "mode": "due_soon", "days": 3, "label": "8D report target date in N days"},
    "eight_d_overdue": {"kind": "eight_d", "mode": "overdue", "days": 2, "label": "8D report overdue, repeat every N days"},
}

# Where a notification's link points in the SPA (relative to /{company_slug}/).
LINK_PATHS = {"complaint": "complaints/{id}", "eight_d_report": "eight-d/{id}", "eight_d_section": "eight-d",
              "task": "tasks",
              "support_ticket": "support/{id}", "support_access": "settings/support-access"}
