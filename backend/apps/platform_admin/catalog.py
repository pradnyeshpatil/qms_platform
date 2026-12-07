"""Platform-staff roles and permissions (PROJECT_SPEC §16). Code, not data. These are a separate realm from the
tenant RBAC catalog: a tenant permission never applies on a platform route and vice versa."""

ROLES = ("superadmin", "support_agent", "billing", "read_only_analytics")

PERMISSIONS: dict[str, str] = {
    "companies.view": "View company profiles and metadata",
    "companies.manage": "Suspend / activate companies",
    "staff.manage": "Manage platform staff",
    "subscriptions.view": "View subscriptions and plans",
    "subscriptions.manage": "Change subscriptions",
    "plans.manage": "Create and edit plans",
    "support.view": "View support tickets",
    "support.manage": "Work support tickets (reply, assign, change status)",
    "grants.request": "Request access to a company's data",
    "grants.access": "Read company data under an active grant",
    "grants.emergency": "Use emergency access (flagged for review)",
    "analytics.view": "View platform analytics",
    "audit.view": "View the platform audit log",
}

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "superadmin": frozenset(PERMISSIONS),
    "support_agent": frozenset({
        "companies.view", "support.view", "support.manage", "grants.request", "grants.access",
    }),
    "billing": frozenset({"companies.view", "subscriptions.view", "subscriptions.manage", "analytics.view"}),
    "read_only_analytics": frozenset({"companies.view", "subscriptions.view", "analytics.view"}),
}


def can(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
