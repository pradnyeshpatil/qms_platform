# API design (through Phase 1)

Base `/api/v1/`. JSON, snake_case, session cookie + `X-CSRFToken` on unsafe methods. OpenAPI at `/api/docs/`.
Lists are paginated `{count, next, previous, results}` except small reference lists (plants, departments, roles).
Errors: DRF default (`{field: [msgs]}` or `{detail}`); some carry a machine `code`
(`password_change_required`, `company_inactive`).

Status conventions: **401/403** unauthenticated · **403** authenticated member lacking the permission ·
**404** not a member / cross-tenant object / out-of-scope record · **400** validation or rule violation.

## Public / auth (`/api/v1/auth/…`, `/api/v1/health/`)

| Method & path | Notes |
|---|---|
| `GET /health/` | Liveness + DB check |
| `GET /auth/csrf/` | Sets the CSRF cookie |
| `POST /auth/register/` | Creates company + seeded workspace + admin, signs in |
| `POST /auth/login/` | `{email,password}` **or** `{workspace,username,password}` |
| `POST /auth/logout/` | |
| `GET /auth/me/` | User, `must_change_password`, memberships with `role` and `permissions {code: scope}` |
| `POST /auth/change-password/` | `{current_password,new_password}`; clears the forced-change flag |
| `POST /auth/send-verification/` | Emails a signed link to the signed-in user's address; `{sent}`. Throttled |
| `POST /auth/verify-email/` | `{token}`; public, the link is the credential. `/auth/me/` reports `email_verified` |
| `POST /auth/password-reset/` | `{email}`; always the same 200 answer; throttled (5/h per IP) |
| `POST /auth/password-reset/confirm/` | `{uid,token,new_password}`; single use, revokes the user's sessions |
| `GET /auth/invitations/preview/?token=` | Company/email for the accept page; 400 for any bad token |
| `POST /auth/invitations/accept/` | `{token,password?}`; new account sets a password and is signed in; existing account must already be signed in |

## Tenant (`/api/v1/c/{slug}/…`) — permission required

| Resource | Endpoints → permission |
|---|---|
| `customers/` | list/retrieve `customers.view` · create `.create` · update `.update` · delete `.delete` |
| `complaints/` | list/retrieve `complaints.view` (scoped) · create `.create` · update `.update` (+`.assign` to change owner, `.close` to resolve/close) · delete `.delete` |
| `eight-d-reports/` | list/retrieve `eight_d_reports.view` (scoped; retrieve returns header + every section) · create `.create` (body `complaint`; title/leader/approver default) · `PATCH` header `.update` (+`version`) · delete `.update` (drafts only) |
| `eight-d-reports/{id}/data/{d0,d2,d4,d8}/` | `GET` `.view` · `PATCH` `.update` — body carries `version`; stale ⇒ `409 edit_conflict` |
| `eight-d-reports/{id}/sections/{D0..D8}/status/`, `owner/` | `.update` — `complete` runs the section's minimum-content checks |
| `eight-d-reports/{id}/request-approval/` | `.update` — needs D1,D2,D3,D4,D5,D6,D8 complete and an approver; locks the report |
| `eight-d-reports/{id}/decide/` | `eight_d_reports.approve` — `approved` needs `signed_name`, `rejected` needs `comment`; approval writes a snapshot |
| `eight-d-reports/{id}/submit/`, `close/` | `.update` — submit records `method` + `recipient`, writes a second snapshot |
| `eight-d-reports/{id}/reopen/` | `eight_d_reports.reopen` — `reason` required, bumps `revision` |
| `eight-d-reports/{id}/revisions/`, `revisions/{rev_id}/` | `.view` — immutable snapshots (what the PDF renders from) |
| `eight-d-{team-members,containment-actions,why-steps,fishbone-causes,corrective-actions,validations,preventive-actions}/` | list/retrieve `.view` (`?report=`) · create/update/delete `.update` (rows carry `version`; report must be editable) |
| `eight-d-{containment,corrective,validations,preventive}-actions/{id}/create-task/` | `tasks.create` — links a task to the action row |
| `custom-fields/` | list/retrieve any member (`?entity_type=eight_d_report&section=&is_active=`) · create/update `custom_fields.manage` · no delete (deactivate with `is_active=false`) |
| `eight-d-reports/{id}` `PATCH {custom_data, version}` | report-level company fields · `sections/{D0..D8}/custom/` `POST {custom_data, version}` for a section's fields; `null` clears a value; errors come back as `fields["custom_data.<key>"]` |
| `tasks/` | list/retrieve `tasks.view` (scoped) · create `.create` (assigning someone else needs `.assign`) · update `.update` · delete `.update` |
| `tasks/{id}/complete/`, `change-status/` | `tasks.complete` for done · `tasks.update` to reopen; filters `mine`, `open`, `overdue`, `complaint`, `eight_d_report` |
| `dashboard/` | `complaints.view` (scoped counts) |
| `plants/`, `departments/` | list/retrieve any member · write `plants.manage` / `departments.manage`; delete refused while in use |
| `roles/` | list/retrieve `users.view` · create/update/delete `roles.manage` (body `permissions: [{code, scope}]` replaces grants) |
| `permissions/` | catalog, `roles.manage` |
| `employees/` | list/retrieve `users.view` · `PATCH` `users.update` |
| `employees/invite/` | `users.create` — email invitation |
| `employees/create-username/` | `users.create` — returns `temporary_password` once if generated |
| `employees/{id}/resend-invitation/`, `revoke-invitation/` | `users.create` |
| `employees/{id}/deactivate/`, `reactivate/` | `users.deactivate` |
| `employees/{id}/reset-password/` | `users.update` — username-only accounts; returns `temporary_password` once |

| `notifications/` (+ `?unread=1`), `notifications/{id}/read/`, `notifications/read-all/`, `notifications/unread-count/` | any member, always the caller's own |
| `notification-preferences/` | GET / PUT `{preferences:[{type,email_enabled}]}`, any member |
| `reminder-rules/` , `reminder-rules/{key}/` | `notifications.configure`; PATCH `{enabled,days}`; defaults created on first read |
| `share-links/` (+ `?report=`), `share-links/{id}/`, `share-links/{id}/revoke/`, `share-links/{id}/access-log/` | `reports.share`, and the caller must be able to view the report. POST `{report, revision?, expires_in_days?, password?, allow_download_pdf?, recipient_name?, recipient_email?, notify_on_view?}` returns `token` + `url` once; needs a verified email (403 `email_not_verified`) |
| `comments/` POST also accepts `mentions: [membership ids]` | notifies them (only people who can see the record) |

### Public share API (`/api/v1/public/share/{token}/…`, no session, no tenant)

| Path | Notes |
|---|---|
| `GET /` | Metadata only: company, report number/title, revision, `requires_password`, `allow_download_pdf`, `expires_at` |
| `POST unlock/` | `{password}` -> `{access}` (signed, 30 min, bound to the link). 5 wrong passwords in 15 min lock the link (429 `link_locked`) |
| `GET report/` | Sanitised frozen snapshot + `customer_visible` comments. Password links need the access token (`X-Share-Access` header or `?access=`), else 401 `password_required` |
| `GET pdf/` | Same access rules; 403 when the link disallows PDF |

Unknown token 404; expired 410 `link_expired`; revoked or company suspended 410 `link_revoked`. Throttled per IP (60/min read, 10/min unlock).
Every response: `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`, `Referrer-Policy: no-referrer`.

### Phase 5 tenant additions (`/api/v1/c/{slug}/…`)

| Path | Notes |
|---|---|
| `subscription/` | GET plan, status, effective status, `read_only_mode`, `in_grace_period`, limits, features, usage (`settings.manage`) |
| `support/tickets/` (+ `?status=&priority=&category=&search=`), `support/tickets/{id}/` | `support.create`; POST `{subject, description, category?, priority?, related_target_type?, related_target_id?}` (multipart `files` allowed). Detail carries **public** messages only. Works in read-only mode |
| `support/tickets/{id}/reply/`, `…/close/`, `…/attachments/{aid}/` | `support.create`; reply takes `body` (+ `files`); download is `nosniff`, `attachment`, no-store |
| `support/tickets/{id}/grant-access/` | `support_access.manage`; `{duration_hours}` lets the assigned agent read company data (403/400 if nobody who can use a grant is assigned) |
| `support-access/` , `support-access/{id}/approve|deny|revoke/` | `support_access.manage`: every access request / emergency grant with `access_count`, `last_accessed_at` |

New error codes: `subscription_read_only`, `plan_limit_reached`, `feature_not_in_plan` (all 403).

### Platform API (`/api/v1/platform/…`, separate realm: own sign-in, session flag, permission catalog)

| Path | Permission | Notes |
|---|---|---|
| `auth/login/` -> `auth/mfa/setup/` -> `auth/mfa/setup/confirm/` or `auth/mfa/verify/`; `auth/logout/`, `auth/me/` | public / any staff | Throttled (`platform_auth`), lockout, IP allowlist. `login` answers `{next}` |
| `staff/`, `staff/{id}/` (PATCH `role,is_active,allowed_ips`), `staff/{id}/reset-mfa/` | `staff.manage` | Last active superadmin is protected |
| `companies/` (`?status=&search=`), `companies/{id}/`, `…/suspend/`, `…/activate/` | `companies.view` / `companies.manage` | Metadata only; suspend needs a reason (10+ chars) |
| `plans/`, `plans/{id}/` (no delete) | `subscriptions.view` / `plans.manage` | Deactivate instead of delete |
| `subscriptions/` (`?status=&company=`), `…/{id}/`, `…/change-plan/`, `…/set-status/`, `…/extend-trial/`, `…/terms/` (PATCH), `…/events/` | `subscriptions.view` / `subscriptions.manage` | Every change is a `SubscriptionEvent` and a platform audit entry |
| `access-grants/` (+`emergency/`, `{id}/review/`, `{id}/revoke/`) | `grants.request` / `grants.emergency` | Agents see their own grants, superadmins all |
| `company-data/{company_id}/complaints/[{id}/]`, `…/eight-d-reports/[{id}/]` | `grants.access` + an **active grant** (403 `no_active_grant`) | Read-only; every read audited on both sides |
| `support/tickets/` (+ `?mine=&unassigned=&company=`), `{id}/`, `reply/` (`visibility`, `status`), `assign/`, `set-status/`, `set-priority/`, `escalate/`, `attachments/{aid}/` | `support.view` / `support.manage` | Includes internal notes |
| `analytics/overview/` | `analytics.view` | Aggregates only: companies, growth, subscriptions + MRR, usage, support, pending emergency reviews |
| `audit-log/` (`?action=&company=`) | `audit.view` | Append-only |

Search/filter/order: `?search=`, `?ordering=`, plus `status`, `severity`, `customer`, `owner`, `overdue` where relevant.

## Rules worth testing against

* Never send `company`/`company_id` (400). Reference ids (role, department, plant, customer, owner) must belong to the active company.
* Every endpoint must declare a permission (or `authz_exempt`); enforced by a test.
* Secrets (`temporary_password`, `dev_invite_url`) appear only in the response that created them; `dev_invite_url` only when `DEBUG`.
