# Database schema (through Phase 1)

```mermaid
erDiagram
    COMPANY ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : "belongs via"
    COMPANY ||--o{ ROLE : owns
    ROLE ||--o{ ROLE_PERMISSION : grants
    PERMISSION ||--o{ ROLE_PERMISSION : "granted as"
    ROLE ||--o{ MEMBERSHIP : "assigned to"
    COMPANY ||--o{ PLANT : has
    COMPANY ||--o{ DEPARTMENT : has
    PLANT ||--o{ DEPARTMENT : "optionally contains"
    PLANT ||--o{ MEMBERSHIP : "primary plant"
    DEPARTMENT ||--o{ MEMBERSHIP : "primary department"
    MEMBERSHIP ||--o{ INVITATION : receives
    COMPANY ||--o{ CUSTOMER : has
    COMPANY ||--o{ COMPLAINT : has
    CUSTOMER ||--o{ COMPLAINT : raises
    MEMBERSHIP ||--o{ COMPLAINT : owns
    DEPARTMENT ||--o{ COMPLAINT : "tagged"
    PLANT ||--o{ COMPLAINT : "tagged"
    COMPANY ||--o{ NUMBER_SEQUENCE : counts

    COMPANY { uuid id PK; string slug UK "immutable"; string name; string status "trial|active|suspended|cancelled|deleted_pending"; datetime trial_ends_at; string timezone }
    USER { uuid id PK; string email UK "nullable, unique ci"; string first_name; string last_name; string phone; bool must_change_password; string password "argon2" }
    MEMBERSHIP { uuid id PK; uuid user_id FK; uuid company_id FK; uuid role_id FK; uuid department_id FK; uuid plant_id FK; string username "unique per company ci"; string employee_id "unique per company ci"; string status "invited|active|inactive" }
    PERMISSION { int id PK; string code UK; string module }
    ROLE { uuid id PK; uuid company_id FK; string name "unique per company ci"; bool is_system; string system_key; bool is_active }
    ROLE_PERMISSION { int id PK; uuid role_id FK; int permission_id FK; string scope "all|department|assigned" }
    PLANT { uuid id PK; uuid company_id FK; string name; string code; bool is_active; datetime deleted_at }
    DEPARTMENT { uuid id PK; uuid company_id FK; uuid plant_id FK; string name; bool is_active; datetime deleted_at }
    INVITATION { uuid id PK; uuid membership_id FK; string token_hash UK "sha256"; datetime expires_at; datetime accepted_at; datetime revoked_at }
    CUSTOMER { uuid id PK; uuid company_id FK; string name; string status; datetime deleted_at }
    COMPLAINT { uuid id PK; uuid company_id FK; string number "CMP-YYYY-NNNNN"; uuid customer_id FK; uuid owner_id FK; uuid department_id FK; uuid plant_id FK; string severity; string status; date due_date; datetime deleted_at }
    NUMBER_SEQUENCE { int id PK; uuid company_id FK; string key; int year; int last_value }
    MEMBERSHIP ||--o{ NOTIFICATION : receives
    MEMBERSHIP ||--o{ NOTIFICATION_PREFERENCE : sets
    COMPANY ||--o{ REMINDER_RULE : configures
    REMINDER_RULE ||..o{ REMINDER_LOG : "dedupes via rule_key"
    EIGHT_D_REPORT ||--o{ SHARE_LINK : shared
    REPORT_REVISION ||--o{ SHARE_LINK : frozen
    SHARE_LINK ||--o{ SHARE_ACCESS_LOG : logs
    NOTIFICATION { uuid id PK; uuid company_id FK; uuid recipient_id FK; string type; string title; text body; string target_type; uuid target_id; datetime read_at; datetime emailed_at }
    NOTIFICATION_PREFERENCE { int id PK; uuid membership_id FK; string type; bool email_enabled "unique (membership,type)" }
    REMINDER_RULE { int id PK; uuid company_id FK; string key "unique per company"; bool enabled; int days }
    REMINDER_LOG { int id PK; uuid company_id FK; string rule_key; string target_type; uuid target_id; uuid recipient_id FK; string window "UNIQUE over all six" }
    SHARE_LINK { uuid id PK; uuid company_id FK; uuid report_id FK; uuid revision_id FK; string token_hash UK "sha256"; string token_hint; datetime expires_at; datetime revoked_at; string password_hash "argon2, optional"; bool allow_download_pdf; int view_count }
    SHARE_ACCESS_LOG { uuid id PK; uuid link_id FK; string outcome "viewed|pdf|unlocked|bad_password|locked|denied"; ip ip_address; datetime created_at }
```
`USER.email_verified_at` (nullable) records proof of control of the email address.

## Constraints worth knowing

| Constraint | Purpose |
|---|---|
| `uniq_user_email_ci` (partial, email not null) | Email unique case-insensitively; username-only users have `NULL` |
| `uniq_membership_user_company` | One membership per user per company |
| `uniq_membership_company_username_ci` | Username unique **per company** |
| `uniq_membership_company_employee_id_ci` (employee_id ≠ '') | Employee IDs unique per company |
| `uniq_role_company_name_ci`, `uniq_role_company_system_key` | Role names unique per company; one of each system role |
| `uniq_plant/department_company_name_ci` (not deleted) | No duplicate names among live rows |
| `uniq_number_sequence` + `SELECT … FOR UPDATE` | Gap-free-ish, race-free complaint numbers per company/year |
| `Invitation.token_hash` unique | Token lookup by hash only; raw token never stored |

`Membership.role/department/plant` use `PROTECT`: reference data in use is deactivated, not deleted.
Soft delete (`deleted_at`) on business records via `TenantModel`.

## Phase 5 tables

| Table | Notes |
|---|---|
| `subscriptions_plan` | `code` unique, price/currency/interval, `limits` and `features` JSON, `is_active` |
| `subscriptions_subscription` | One per company (`OneToOne`); `status`, `trial_ends_at`, `current_period_end`, `ended_at`, `grace_days`, `overrides` JSON, `billing_provider`, `external_customer_id` |
| `subscriptions_subscriptionevent` | History: created, plan_changed, status_changed, trial_extended, terms_updated, expired |
| `platform_admin_platformstaff` | `OneToOne` to `User`, `role`, encrypted `totp_secret`, `mfa_enrolled_at`, `last_totp_step`, `allowed_ips` |
| `platform_admin_platformauditlog` | Append-only (model, queryset and a PostgreSQL trigger, like `audit_activitylog`); `company` is a non-constrained FK |
| `platform_admin_supportaccessgrant` | company, staff, reason, `duration_hours`, `approved_at/by`, `approval_kind` (customer / ticket / emergency), `expires_at`, `denied_at`, `revoked_at`, `emergency`, `reviewed_*`, `access_count`, `last_accessed_at`; status is derived |
| `support_ticket` | `TenantModel`; `uniq_ticket_company_number`; assigned agent -> `PlatformStaff`; related record is a pointer (type + id), no FK |
| `support_ticketmessage` | `visibility` public / internal; author is a company user **or** a staff member |
| `support_ticketattachment` | Stored under `support/{company}/{ticket}/{random}`; never the client's file name |

Migrations: `subscriptions.0002` seeds the `standard` plan and gives every existing company a subscription (trialing for `trial` companies, otherwise
active with no end date); `rbac.0003` grants `support_access.manage` to Company Admin roles; `platform_admin.0003` installs the audit-log trigger.
(`platform_admin` and `support` reference each other, so Django splits `platform_admin` into `0001` and `0002`.)

## Migrations

`tenants.0002–0004` convert the original string `Membership.role` into a company-owned `Role` FK: rename old column →
add nullable FK → data migration seeds default roles/plant/departments for every existing company and maps old role strings →
drop the old column and make the FK required.
