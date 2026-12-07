# Phase 5 plan: platform administration

Source: `PROJECT_SPEC.md` §16 (platform superadmin), §17 (support portal), §18 (subscriptions), §4 (MFA, separate realm), §26.
Backend first, then the frontend slice (5.6).

| Slice | Scope | Status |
|---|---|---|
| 5.1 Subscriptions | `subscriptions` app: `Plan`, `Subscription`, `SubscriptionEvent`, the `entitlements` service, trial at registration, backfill migration, read-only mode, enforcement (upload size and storage, custom fields, share links), daily expiry job, tenant `GET subscription/` | Backend done |
| 5.2 Platform realm | `platform_admin` app: `PlatformStaff` (4 roles), two-step sign-in with mandatory TOTP, own permission catalog, IP allowlist, idle/absolute timeouts, append-only `PlatformAuditLog`, staff management, `create_platform_staff` command | Backend done |
| 5.3 Company management | Companies list/detail (metadata only), suspend / activate with reason, subscription management (plan, status, trial extension, terms, overrides, events), plans CRUD, platform analytics, audit log API | Backend done |
| 5.4 Support access | `SupportAccessGrant`: request, customer approval, ticket-initiated auto-approval, emergency access + review, revoke, expiry, read-only company-data endpoints, double audit trail | Backend done |
| 5.5 Support portal | `support` app: tickets, public/internal messages, attachments, assignment, priority, escalation; tenant API and platform API; "grant access for this ticket" | Backend done |
| 5.6 Frontend | Platform-admin shell and login (MFA), companies, subscriptions/plans, support inbox, grants, analytics; tenant support pages, support-access list, subscription page, read-only banner | Done |

## Decisions (defaults, override if you disagree)

* **Separate realm, same Django session store.** Platform staff are dedicated `User` rows with no company membership (an email that already belongs to a
  company member is refused). They sign in at `/api/v1/platform/auth/…`; the tenant login refuses them and a platform session has no tenant access (404).
  A platform session is a normal session plus a flag that is only set after the second factor. A separate cookie name is **not** done (it would need a
  custom session middleware); the flag, timeouts and per-request checks give the same isolation. Revisit in Phase 6 if a separate cookie domain is wanted.
* **Sign-in is two steps and `login()` only runs after MFA.** Password -> `{next: mfa_setup | mfa_verify}`; TOTP code (first time: enrol with a secret/QR, then confirm a code).
  TOTP is RFC 6238 (SHA-1, 6 digits, 30 s, ±1 step). A code is single use (`last_totp_step`, spent with a conditional UPDATE). Secrets are Fernet-encrypted at rest
  (`PLATFORM_MFA_KEY`, falls back to `DJANGO_SECRET_KEY`). 5 failures per email / IP / account lock for 15 min (cache; use Redis in production). No recovery codes:
  another superadmin resets MFA (`staff/{id}/reset-mfa/`, audited, kills sessions).
* **Platform roles:** `superadmin` (all), `support_agent` (companies view, tickets, grants), `billing` (companies view, subscriptions, analytics), `read_only_analytics`.
  Separate catalog (`platform_admin/catalog.py`); a test walks every platform route and requires exactly one declared permission, like the tenant routes.
  There must always be one active superadmin.
* **Metadata only by default.** Company list/detail return profile, counts, plan, storage and status, never complaint, 8D, customer or attachment content (tested).
* **Support access:** the default is *approval required*; **ticket-initiated requests are approved automatically** and the company is notified (PROJECT_SPEC §28 #8).
  Max duration 24 h (`PLATFORM_GRANT_MAX_HOURS`), read-only scope, one live grant per staff member and company. A superadmin can use **emergency access** (approved at once,
  flagged until a *different* superadmin reviews it; the company is told immediately). Under an active grant the agent gets read-only complaint and 8D endpoints
  (`company-data/{company_id}/…`: header data, no attachments, no comments); **each read** writes an `ActivityLog` row in the company's own audit log
  (`support_access.viewed`, visible with `audit.view`) and a `PlatformAuditLog` row. Company admins (new permission `support_access.manage`, granted to Company Admin
  by migration `rbac/0003`) see every request, can approve / deny / revoke, and get a notification for requests and emergency use. A ticket link never grants access by itself.
* **Subscriptions are manual** (no gateway): `billing_provider` / `external_customer_id` are reserved. One seeded plan `standard` ($15/month, 5 GB, 25 MB per file, 200 custom fields,
  500 active share links), editable. Plan `limits` (a missing key means unlimited) and `features` (a missing key means not included); a subscription can carry `overrides` on top.
  Only `entitlements.get_limit / has_feature / require_feature / check_count_limit` read them; feature code never reads prices or limits from settings (the old
  `ATTACHMENT_*` settings remain only as the fallback for a company without a subscription).
* **Lifecycle:** trialing -> active -> past_due -> cancelled (access until period end) -> expired. An *effective status* is computed on every request, so enforcement does not
  depend on Celery Beat; the hourly job only persists `expired` and logs it. After access ends there are `SUBSCRIPTION_GRACE_DAYS` (7, per-subscription override) of normal use,
  then the workspace is **read-only** (writes get 403 `subscription_read_only`; reads, exports and the support portal keep working; nothing is deleted). Limits answer 403
  `plan_limit_reached` / `feature_not_in_plan`; file size and storage keep their field-level 400.
* **Suspend vs read-only:** *suspended* (platform action, reason required, audited in both audit logs) blocks the whole workspace (403 `company_inactive`); an expired
  subscription only makes it read-only. Reactivating restores `trial` or `active` according to the subscription.
* **Support portal:** `Ticket` (per-company number `TCK-YYYY-00001`), `TicketMessage.visibility public|internal`, `TicketAttachment` (same type/size validation as complaint attachments,
  at most 5 per message, internal ones hidden from customers). Customers use `/c/{slug}/support/tickets/` (`support.create`, works even in read-only mode); agents use
  `/platform/support/tickets/`. Customer endpoints only read messages through `services.public_messages`. A public agent reply moves the ticket to *Waiting for customer* and
  notifies the creator (in-app + email); a customer reply moves it to *Waiting for support* and reopens a resolved ticket; closed tickets are final. Replying to an unassigned ticket claims it.
  Related complaint / 8D is a validated pointer only.

## Out of scope (kept for later)

SLA timers and escalation rules, reply-by-email, payment gateway (Stripe) and invoicing, tax/VAT, a per-company `Company.status = cancelled` flow, platform "view as" impersonation,
customer-visible agent presence, company data under a grant beyond complaints and 8D headers (comments, attachments, tasks), platform settings screen, MFA recovery codes,
separate platform cookie, Redis-backed throttle counters (Phase 6).
