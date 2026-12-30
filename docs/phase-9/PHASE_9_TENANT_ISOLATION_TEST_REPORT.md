# Phase 9 — Stage 5: Tenant Isolation, RBAC & Authorization Test Report

> **Test Suite:** `backend/tests/integration/test_security_authorization_matrix.py` (plus existing `test_tenant_isolation_and_rls.py`, `test_auth_and_orgs.py`, `test_experience_api.py`, `test_support_tickets_api.py`, `test_campaigns_api.py`, `test_segments_api.py`, `test_ml_registry.py`, `test_ml_inference.py`, `test_ml_monitoring.py`, `test_migrations.py`)  
> **Database Role Under Test:** `customer360_app` (`NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`) on PostgreSQL `17.12` (`customer360_test`, Alembic head `0013_phase9_db_privileges`).

---

## 1. Roles & Domains Exercised

- **All 5 live roles tested:** `OWNER` (`68` perms), `ADMIN` (`67` perms), `ANALYST` (`24` perms), `SUPPORT_AGENT` (`23` perms), `VIEWER` (`12` perms).
- **All 14 domains covered across Stage 5 + domain suites:** Organizations, Audit Logs, Source Systems, Ingestion, Customers, Customer Identifiers, Identity Reviews/Merges, Analytics, ML Models, Predictions/Monitoring, Segments, Interactions/Follow-ups/Feedback (incl. `internal_note`), Support Tickets, and Campaigns/Events.
- **Role-permission drift:** `0` drift between `backend/app/core/permissions.py` and PostgreSQL `roles.permissions_json` (`test_migrations.py`).

---

## 2. Attack Scenarios & Verified Outcomes

| # | Attack Scenario | Verification Layer | Observed Result |
|---:|---|---|---|
| 1 | Cross-tenant object reads (customer, interaction, support ticket, segment, campaign, audit log) | API (Org B → Org A UUIDs) | `404` for domain objects; `403` for `/organizations/{org_a}/audit-logs` |
| 2 | Cross-tenant updates (`PATCH` customer, ticket, campaign) | API (Org B → Org A UUIDs) | `404` — zero state mutated |
| 3 | Guessed UUID IDOR (`GET /customers/{random_uuid}`) | API | `404` |
| 4 | Unauthorized role escalation (`ADMIN` inviting `OWNER`, `ADMIN` calling `/transfer-ownership`) | API | `403` |
| 5 | Organization switching & old refresh-token family revocation | API + Frontend Vitest | Old refresh token revoked; cache cancelled/cleared before binding new org session |
| 6 | Inactive/suspended membership with live JWT (`status='suspended'`) | API + DB state update | Immediate `403` on `/api/v1/customers` |
| 7 | Manipulated tenant context (`X-Organization-ID` header + `?organization_id=` query override) | API | Ignored; JWT `org_id` enforced → `404` |
| 8 | Direct API calls bypassing frontend restrictions | API | All server dependencies enforce `require_permission` |
| 9 | Unauthorized access to `internal_note` interactions (`ANALYST`, `SUPPORT_AGENT`, `VIEWER`) | API | `403`/`404` (`ADMIN` allowed `200`) |
| 10 | Unauthorized ML model registration (`SUPPORT_AGENT`, `VIEWER`) | API | `403` |
| 11 | Unauthorized file ingestion & campaign creation (`SUPPORT_AGENT`, `VIEWER`) | API | `403` |
| 12 | Analytics access gate (`VIEWER` blocked vs. `ANALYST` allowed) | API | `VIEWER` → `403`, `ANALYST` → `200` |

---

## 3. Direct PostgreSQL Isolation & Least-Privilege Evidence (Independent of API)

Executed directly against `customer360_test` using the restricted `customer360_app` runtime role:

- **Missing tenant context (`app.current_org_id` unset):** `SELECT COUNT(*) FROM customers` → **`0`** rows.
- **Wrong tenant context (`app.current_org_id = org_b`):** `0` Org A rows visible across `customers`, `interactions`, `support_tickets`, `customer_segments`, and `campaigns`.
- **Composite tenant foreign key enforcement:** Direct `INSERT INTO support_tickets` with `(organization_id=org_b, customer_id=cust_a)` raised PostgreSQL **`DBAPIError` (FK violation)** even when bypassing the API.
- **Append-only immutability:** `DELETE FROM audit_logs` and `DELETE FROM campaign_events` raised **`ProgrammingError` (`InsufficientPrivilege`)**; Stage 1 live probe confirmed `UPDATE` and `DELETE` on `audit_logs` are blocked.
- **Migration `0013_phase9_db_privileges` (`SEC-014`):** Revoked `DELETE` from `customer360_app` on 13 Phase 2–4 tables (`customers`, `customer_identifiers`, `customer_merge_history`, `identity_match_reviews`, `ingestion_batches`, `orders`, `order_items`, `transactions`, `organizations`, `organization_invitations`, `refresh_tokens`, `source_systems`, `users`); verified `DELETE FROM customers`, `orders`, and `transactions` raise **`ProgrammingError` (`InsufficientPrivilege`)**. Retained `DELETE` strictly on the 4 tables executing SQL `DELETE` in runtime services (`user_roles`, `organization_memberships`, `ingestion_records`, `rate_limit_buckets`).
- **Audit-log filtering & pagination (`SEC-009`):** Verified `action=campaign.created`, `limit=2&offset=0`, and `403` denial for callers without `audit:read` (`ANALYST`).
- **Forced RLS table count:** **`28/28` tenant-owned tables** enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`. Five global/pre-auth/system tables intentionally omit RLS (`alembic_version`, `roles`, `users`, `refresh_tokens`, `rate_limit_buckets`).

---

## 4. Residual Authorization Risks

- `SEC-012` (Low): Stateless access JWTs lack a server-side `jti` denylist (15-min max window after logout for non-revoked memberships).
- `SEC-011` (Medium): Browser refresh tokens reside in `sessionStorage` rather than `HttpOnly; Secure; SameSite` cookies (deferred to commercial SaaS GA).
- No verified cross-tenant leak or privilege escalation vulnerability remains open.
