# Phase 2 Setup & Design Decisions

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-22

---

## 1. Key Phase 2 Decisions

| Decision | Choice | Rationale |
|---|---|---|
| **Auth Libraries** | `argon2-cffi 25.1.0`, `PyJWT 2.15.1`, `email-validator 2.4.0` | Maintained, minimal libraries directly supporting Argon2id, explicit-algorithm JWT verification, and Pydantic `EmailStr` |
| **Schema Scope** | 16 exact MVP Core tables + `refresh_tokens` + `organization_invitations` | Matches `DATABASE_DESIGN.md` faithfully while adding only the 2 auth/invitation lifecycle tables required by Phase 2 |
| **Role Model** | 5 roles (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`) | Resolves Phase 0 (7 roles) vs Phase 2 (5 roles) conservatively; `roles` table supports future additions cleanly |
| **Runtime vs Migration DB Role** | `customer360_app` (`NOSUPERUSER`, `NOBYPASSRLS`) vs `customer360_dev` | Prevents superuser bypass of PostgreSQL RLS during ordinary application requests |
| **Audit Log Immutability** | `GRANT SELECT, INSERT` only + Core `INSERT` without `RETURNING` | Enforces DB-level append-only immutability while keeping NULL-org global auth events write-only under strict RLS |
| **Invitation Delivery** | Token returned only when `EXPOSE_INVITATION_TOKEN_FOR_DEV=true` (blocked in staging/prod) | No email provider invented; production email delivery deferred cleanly |
| **Refresh Token Concurrency** | `SELECT ... FOR UPDATE` inside DB transaction | Guarantees two concurrent refresh requests with the same token cannot both succeed (`[200, 401]` verified) |
| **Ownership Transfer** | Explicit `POST /organizations/{id}/transfer-ownership` endpoint | Atomic promotion of target active member to `OWNER` and demotion of prior `OWNER` to `ADMIN` |

---

## 2. Environment Variables Added in Phase 2

| Variable | Purpose |
|---|---|
| `MIGRATION_DATABASE_URL` | Admin/owner PostgreSQL URL used strictly by Alembic and role bootstrap |
| `TEST_MIGRATION_DATABASE_URL` | Admin/owner PostgreSQL URL for disposable test DB verification |
| `APP_DB_USER` / `APP_DB_PASSWORD` | Restricted runtime role credentials used by `bootstrap_db_roles.py` |
| `JWT_SECRET_KEY` | Signing secret (>= 32 chars required in staging/prod and whenever provided) |
| `JWT_ALGORITHM` | Explicit allowlist (`HS256`, `HS384`, `HS512`) |
| `JWT_ISSUER` / `JWT_AUDIENCE` | Issuer and audience claims enforced on decode |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Short-lived access token TTL (default `15`) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh token TTL (default `7`) |
| `INVITATION_EXPIRE_HOURS` | Invitation expiry window (default `72`) |
| `EXPOSE_INVITATION_TOKEN_FOR_DEV` | Dev/test flag only; rejected when `APP_ENV` is `staging`/`production` |
