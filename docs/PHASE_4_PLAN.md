# Phase 4 plan — notifications, reminders, share links, account emails

Source: `PROJECT_SPEC.md` §12, §15, §4, §3.3, §13, §26. **Backend first**, then the frontend (bell, preferences, reminder settings, share dialog, public page).
Custom fields for 8D reports were delivered early in Phase 3. The audit-history UI already exists from Phase 2.

| Slice | Scope | Status |
|---|---|---|
| 4.1 Notifications | Celery + Redis wiring, `notifications` app (`Notification`, `NotificationPreference`), `notify()` service, domain-event hooks, email delivery task, API (list / unread count / read / read-all / preferences) | Backend done |
| 4.2 Reminders | `ReminderRule` (defaults seeded lazily), `ReminderLog` (DB-unique dedupe), Celery Beat scan, company-time-zone "today", rules API (`notifications.configure`) | Backend done |
| 4.3 Account emails | Email verification (needed before external sharing), self-service password reset (carried gap from Phase 1) | Backend done |
| 4.4 Share links | `ShareLink` + `ShareAccessLog`, tenant API (create / list / revoke, `reports.share`), public token API (meta, unlock, report, PDF), throttling, brute-force lock | Backend done |
| 4.5 Frontend | Bell + notification list, preferences, reminder rules screen, share dialog + link list, public `/s/:token` page, verify-email and password-reset pages, @mentions | Done |

## Decisions (defaults, override if you disagree)

* **In-app notification rows are written synchronously inside the domain transaction** (rolled back with it). Only *email* delivery is a Celery
  task, enqueued with `transaction.on_commit`, so nothing is sent for a rolled-back change. In tests Celery runs eagerly.
* **Recipients:** never the actor themself, only `active` memberships, de-duplicated. Per-user, per-type email opt-out (default: email on).
* **Events that notify:** task assigned / reassigned (new + old assignee) / completed (creator), complaint owner or assignee added,
  8D approval requested (approver), approved / rejected (team leader + requester), 8D submitted (team leader), 8D section owner set, comment @mentions,
  reminders. Mentions are sent by the client as `mentions: [membership ids]` (validated: same company, may view the target).
* **Reminder rules** (per company, seeded on first use): `task_due_soon` (2 d), `task_overdue` (repeat every 1 d), `complaint_due_soon` (3 d),
  `complaint_overdue` (every 2 d), `eight_d_due_soon` (3 d), `eight_d_overdue` (every 2 d). Fields: `enabled`, `days`. Recipients: task assignee;
  complaint owner + assignees; 8D team leader.
* **Dedupe:** `ReminderLog` unique on `(company, rule_key, target_type, target_id, recipient, window)`; the scan inserts first and sends only if the insert
  won. Window = `due` for due-soon, `overdue-<period index>` for repeating overdue reminders.
* **"Today"** is evaluated in `Company.timezone`; the hourly Beat job skips companies before 07:00 local time (`REMINDER_HOUR_LOCAL`).
* **Share links target a `ReportRevision`** (approved or submitted, immutable) of an 8D report. Complaint-response links are deferred: complaints have no frozen
  snapshot yet. Token: 32 random bytes, shown once, only its SHA-256 stored. Optional password (Argon2 hash), expiry (default 14 d, max 90 d), revocable.
* **Email verification gates sharing:** a user whose email is unverified gets 403 `email_not_verified` when creating a link. Existing users start unverified.
* **Public API** is outside the tenant session: no cookies needed, CSRF-exempt GET/POST, throttled per IP, 5 wrong passwords in 15 min locks the link
  (429), every attempt in `ShareAccessLog`. Responses carry `Cache-Control: no-store`, `X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`.
  Exposed: the snapshot (same content as the PDF, ids stripped) and `customer_visible` comments. **Attachments are not exposed** in this slice.
* **Password reset** uses Django's token generator (single use because it hashes the current password), never reveals whether an email exists, throttled.

## Out of scope (kept for later)

Digest emails, WebSocket push, Excel import (optional in the spec), customer accounts / acknowledge button, attachment sharing, per-company time-of-day for reminders.

## Frontend (4.5)

* **Bell** (`features/notifications/NotificationBell.tsx`) in the sidebar header and the mobile top bar: unread badge polled every 30 s (paused while
  the tab is hidden), latest eight items, mark-all-read. `/:slug/notifications` is the full list plus per-type email switches (optimistic, rolled back on error).
* **Reminder rules** at `/:slug/settings/reminders` (`notifications.configure`): enable/disable and days, validated 1 to 60 before saving.
* **Share dialog** on the 8D report header (approved / submitted / closed) and a "Customer links" list in the Snapshots tab: revision choice, contact,
  expiry, optional password, PDF and notify switches. The link is shown once with a copy button; revoke asks for confirmation. An unverified user gets a
  "Verify your email first" notice with a one-click send; people who can share also see a dismissible banner until they verify.
* **Public page** `/s/:token` (no login, no workspace chrome, `noindex`): password form first when needed (nothing is requested before unlocking; the access
  token travels in an `X-Share-Access` header, not the URL), then the frozen report, customer-visible notes and a PDF button when allowed. Clear screens for
  expired, revoked, unknown and locked links.
* **Auth pages:** `/forgot-password`, `/reset-password?uid&token`, `/verify-email?token`; "Forgot your password?" on the email sign-in form.
* **Comments:** a "Mention a colleague" picker adds `@Name` to the text and sends `mentions` (only names still in the text are sent).
* Not done: attachments on shared links, complaint share links, notification grouping, a customer "acknowledge" button.
