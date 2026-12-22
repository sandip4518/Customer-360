# Phase 2 Implementation Plan

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** Phase 2 — Authentication, Organizations, RBAC, Multi-Tenancy, and Core Database  
**Baseline Commit:** `ff5aa3e` (`feat(backend): establish phase 1 backend foundation`)  
**Status:** Completed (Phase 2 verified; stopped prior to Phase 3)  
**Date:** 2026-12-22

---

## 1. Existing Architecture & Environment Findings

- **Git:** Clean working tree at `ff5aa3e` on `main`. No remote configured.
- **Docker PostgreSQL:** `customer360-postgres` (`postgres:17-alpine`, `PostgreSQL 17.12`) running healthy on host port `5433->5432`.
- **Current DB State (both `customer360` and `customer360_test`):**
  - `public` tables: `[]` (Phase 1 intentionally created zero permanent tables).
  - Existing role: `customer360_dev` (`rolsuper=True`, `rolbypassrls=True`). Because superusers bypass PostgreSQL RLS, Phase 2 introduces a dedicated **restricted runtime role** (`customer360_app`: `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`) separate from the migration/admin role.
- **Phase 1 Backend:** Modular monolith using `create_app()` factory, Pydantic Settings v2, JSON logging with secret redaction, `X-Request-ID` middleware, canonical error envelope, SQLAlchemy 2.x + `psycopg` 3, Alembic, root `/health/live` & `/health/ready`.

---

## 2. Reconciled Phase 0 vs. Phase 2 Discrepancies

| Topic | Phase 0 Design | Phase 2 Prompt | Conservative Resolution |
|---|---|---|---|
| **MVP Core Tables** | `DATABASE_DESIGN.md` defines 16 exact MVP Core tables | Prompt gives illustrative list and states to use approved design | Implement **all 16 exact MVP Core tables** from `DATABASE_DESIGN.md`, plus **2 Phase 2 auth-lifecycle tables** (`refresh_tokens`, `organization_invitations`) required for revocable refresh tokens & secure invitations. Zero deferred Phase 6–8 tables (`campaigns`, `support_tickets`, `interactions`, `customer_segments`, `ml_models`, `customer_predictions`). |
| **Role Names** | 7 roles (`org_admin`, `data_engineer`, `data_analyst`, `crm_manager`, `support_agent`, `marketing_analyst`, `viewer`) | 5 roles (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`) | Seed and enforce the 5 Phase 2 roles with explicit permission catalogs. `roles` table supports adding future specialized roles without schema changes. |
| **Public Registration** | `POST /auth/register` created user only | Atomic org + user + `OWNER` membership creation | Follow Phase 2 contract: `POST /api/v1/auth/register` atomically creates organization, user, and `OWNER` membership. Public registration can never assign a role inside an existing organization. |
| **Org/Member API Paths** | `/organizations/current/...` | `/organizations/{organization_id}/...` + `/invitations/accept` | Follow Phase 2 contract (explicit `organization_id` validated against server-verified membership and permissions — never blindly trusted). |

---

## 3. Relevant Requirements & Traceability IDs

- **Functional:** `FR-001` (org creation), `FR-002` (membership), `FR-003` (tenant ownership/isolation), `FR-005` (registration), `FR-006` (auth/tokens/logout), `FR-007` (RBAC), `FR-008` (granular permissions), `FR-046` (immutable audit logs).
- **Non-Functional:** `NFR-005` (maintainability), `NFR-007` (atomic transactions), `NFR-009` (Argon2id hashing), `NFR-010` (env secrets), `NFR-011` (multi-tenant isolation + RLS), `NFR-014` (UUID/TIMESTAMPTZ/NUMERIC/FK integrity), `NFR-015` (structured logging + audit), `NFR-018` (testability).

---

## 4. Database Tables Implemented (18 Total)

### 16 Approved MVP Core Tables (`DATABASE_DESIGN.md`)
1. `organizations` (tenant root)
2. `users` (global accounts, Argon2id hashes)
3. `organization_memberships` (user ↔ org, status `invited|active|suspended`)
4. `roles` (RBAC catalog with `permissions_json`)
5. `user_roles` (tenant-scoped role assignment, composite FK to `organization_memberships`)
6. `source_systems`
7. `ingestion_batches`
8. `ingestion_records`
9. `customers` (with acyclic self-FK `merged_into_customer_id`)
10. `customer_identifiers` (with partial unique index on `external_id`)
11. `identity_match_reviews`
12. `customer_merge_history`
13. `orders` (`NUMERIC(14,2)` + ISO 4217 currency)
14. `order_items` (`NUMERIC(14,2)` + ISO 4217 currency)
15. `transactions` (`NUMERIC(14,2)` + ISO 4217 currency)
16. `audit_logs` (append-only for runtime DB role)

### 2 Phase 2 Auth & Invitation Tables
17. `refresh_tokens` (SHA-256 `token_hash`, `token_family_id`, `user_id`, `active_organization_id`, `expires_at`, `revoked_at`, `replaced_by_id`)
18. `organization_invitations` (org-scoped, `email`, `role_id`, SHA-256 `token_hash`, `status`, `expires_at`, `revoked_at`, `accepted_at`, `invited_by_user_id`, `accepted_by_user_id`)

---

## 5. Authentication & Token Design

- **Password Hashing:** `argon2-cffi` (Argon2id with maintained library defaults, automatic rehash check on login via `check_needs_rehash`). Password policy: 8–128 chars, documented in `PHASE_2_SECURITY_DESIGN.md`.
- **Access Tokens (JWT):** `PyJWT` (`HS256` explicit allowlist — never trusting token `alg` header), configurable `JWT_SECRET_KEY` (>= 32 bytes required outside test defaults or always required), `JWT_ISSUER`, `JWT_AUDIENCE`, `ACCESS_TOKEN_EXPIRE_MINUTES` (default 15 min). Claims: `sub` (user UUID), `org_id` (active org UUID or null if none), `type: "access"`, `jti`, `iss`, `aud`, `iat`, `exp`. Zero PII/passwords in claims.
- **Refresh Tokens:** 32-byte CSPRNG opaque token (`secrets.token_urlsafe(32)`), stored solely as SHA-256 hex digest in `refresh_tokens`. Rotated atomically on `/auth/refresh` using `SELECT ... FOR UPDATE` row lock to prevent concurrent double-use; reuse of a rotated/revoked token revokes the entire `token_family_id`.

---

## 6. Authorization (RBAC) Design

Centralized policy layer in `app/core/permissions.py` and `app/services/authorization.py`:
- Roles: `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`.
- Permissions:
  - `org:read`, `org:update`, `org:transfer_ownership`
  - `members:read`, `members:invite`, `members:remove`, `members:update_role`
  - `roles:read`
  - `audit:read`
- `ADMIN` cannot perform `OWNER`-exclusive actions (`org:transfer_ownership`, assigning/removing/demoting `OWNER`).
- Last active `OWNER` can never be removed or demoted.

---

## 7. Multi-Tenancy & PostgreSQL RLS Strategy

- **Two DB roles:**
  - Migration/admin role (`MIGRATION_DATABASE_URL`, e.g., `customer360_dev`) owns schema and runs Alembic migrations.
  - Runtime application role (`DATABASE_URL`, e.g., `customer360_app`): `LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE`.
- **Transaction-local tenant context (`set_config(..., true)`):**
  - `app.current_org_id` and `app.current_user_id` set strictly inside trusted server transactions via `set_tenant_context()` / `set_user_context()`.
  - Automatically cleared on `COMMIT` / `ROLLBACK` — safe with connection pooling.
- **RLS Policies (`ENABLE` + `FORCE ROW LEVEL SECURITY`):**
  - All pure tenant tables require `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid` for both `USING` and `WITH CHECK`.
  - `organization_memberships`: `SELECT` allows active `app.current_org_id` OR own `app.current_user_id`; writes require `app.current_org_id`.
  - `organizations`: `SELECT` allows `id = app.current_org_id` OR active membership for `app.current_user_id`; `INSERT`/`UPDATE` require `id = app.current_org_id`.
  - `audit_logs`: Runtime role granted `SELECT, INSERT` ONLY (no `UPDATE`, `DELETE`, `TRUNCATE`); `SELECT` scoped to `app.current_org_id`.
  - Narrow `SECURITY DEFINER` function `resolve_invitation_by_token_hash(p_token_hash CHAR(64))` (`SET search_path = pg_catalog, public`) allows `/invitations/accept` and `/invitations/reject` to resolve the target org from an unguessable 256-bit invitation token hash before switching into that org's RLS transaction context.

---

## 8. Migration Sequence

1. **`0001_phase2_core_schema`**: Create all 16 MVP Core tables + `refresh_tokens` + `organization_invitations` with UUID PKs, UTC `TIMESTAMPTZ`, `NUMERIC(14,2)` money, ISO currency checks, composite `(id, organization_id)` unique keys and tenant FKs, partial unique index for `external_id`, indexes, and seed the 5 system roles (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`).
2. **`0002_phase2_rls_and_security`**: Create/grant restricted runtime role permissions (role creation handled via env-parameterized bootstrap script or idempotent SQL when role exists; grants applied to `customer360_app`), enable & `FORCE ROW LEVEL SECURITY` on all tenant tables, create policies, create `resolve_invitation_by_token_hash` helper function, restrict `audit_logs` to `SELECT, INSERT`.

---

## 9. Planned API Endpoints (`/api/v1`)

- Auth: `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`
- Organizations: `GET /organizations`, `GET /organizations/{organization_id}`, `PATCH /organizations/{organization_id}`, `POST /organizations/{organization_id}/transfer-ownership`
- Memberships & Invitations: `GET /organizations/{organization_id}/members`, `POST /organizations/{organization_id}/invitations`, `POST /invitations/accept`, `POST /invitations/reject`, `POST /organizations/{organization_id}/invitations/{invitation_id}/revoke`, `PATCH /organizations/{organization_id}/members/{membership_id}/role`, `DELETE /organizations/{organization_id}/members/{membership_id}`
- Authorization & Audit: `GET /organizations/{organization_id}/permissions`, `GET /organizations/{organization_id}/audit-logs`

---

## 10. Implementation Order

1. Add `argon2-cffi` and `PyJWT` (and `email-validator` for strict Pydantic email validation) to `pyproject.toml`, install into `backend/.venv`, regenerate `requirements.lock`.
2. Extend `app/core/config.py` with JWT & token-lifetime & runtime/migration DB settings (no hardcoded secrets).
3. Implement `app/core/security.py` (Argon2id, JWT, CSPRNG tokens, SHA-256 hashing) and `app/core/permissions.py` (role/permission catalog).
4. Implement SQLAlchemy 2.x typed ORM models (`app/models/`).
5. Add tenant-context helpers (`app/db/tenant.py`) and safe `IntegrityError` handling.
6. Create Alembic migrations `0001_phase2_core_schema` & `0002_phase2_rls_and_security` and bootstrap restricted runtime role `customer360_app` in Docker Postgres (dev + test).
7. Implement repositories, services (`audit`, `auth`, `organization`, `invitation`, `authorization`), Pydantic schemas, FastAPI dependencies, and API v1 routers.
8. Write comprehensive unit, integration, RBAC, refresh-token concurrency/reuse, cross-tenant, RLS, audit immutability, and migration tests.
9. Run full checks (`pytest`, coverage, `ruff`, `mypy`, Phase 0 doc check).
10. Produce all 6 Phase 2 docs (with 5 Mermaid diagrams), update READMEs/specs, commit cleanly, and deliver Final Engineering Report.

---

## 11. Explicitly Excluded From Phase 2

Customer CRUD, CSV/XLSX ingestion, identity resolution, orders/transactions APIs, analytics/RFM, ML models, campaigns, support-ticket workflows, email delivery provider integration (invitation token returned safely in dev/test only, documented), frontend UI screens, and cloud deployment.
