# Phase 2 Database Migrations & Runtime Role Guide

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-22  
**Head Revision:** `0002_phase2_rls_and_security`

---

## 1. Migration Inventory

| Revision | Down Revision | Summary |
|---|---|---|
| `0001_phase2_core_schema` | `None` | Creates all **16 MVP Core tables** from `DATABASE_DESIGN.md` + **`refresh_tokens`** + **`organization_invitations`** (18 tables total), UUID PKs, UTC `TIMESTAMPTZ`, `NUMERIC(14,2)` money, ISO 4217 currency checks, composite tenant FKs, partial unique indexes, and seeds the 5 system roles (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`). |
| `0002_phase2_rls_and_security` | `0001_phase2_core_schema` | Enables and `FORCE`s PostgreSQL Row-Level Security on all 15 tenant tables, creates `resolve_invitation_by_token_hash(CHAR(64))` (`SECURITY DEFINER`, safe `search_path`), and applies least-privilege grants (append-only `audit_logs`, read-only `roles`) to restricted role `customer360_app`. |

---

## 2. Database Role Separation

| Role | Configured Via | Privileges | Purpose |
|---|---|---|---|
| `customer360_dev` *(admin/owner)* | `MIGRATION_DATABASE_URL` | `SUPERUSER`, `CREATEDB`, `CREATEROLE`, `BYPASSRLS` | Runs Alembic migrations and role bootstrap script ONLY |
| `customer360_app` *(runtime)* | `DATABASE_URL` | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS` | Used exclusively by the FastAPI application runtime |

- `audit_logs`: `customer360_app` holds `SELECT, INSERT` ONLY (no `UPDATE`, `DELETE`, `TRUNCATE`).
- `roles`: `customer360_app` holds `SELECT` ONLY.
- Schema `public`: `CREATE` revoked from `customer360_app`.

---

## 3. Running Bootstrap & Migrations

### Bootstrap restricted role (run once per database)
```powershell
# Windows PowerShell (after loading .env into environment)
$env:APP_DB_NAME = "customer360"
backend\.venv\Scripts\python.exe backend\scripts\bootstrap_db_roles.py
$env:APP_DB_NAME = "customer360_test"
backend\.venv\Scripts\python.exe backend\scripts\bootstrap_db_roles.py
```

### Apply migrations
```powershell
Set-Location "d:\Customer 360\backend"
$env:ALEMBIC_DATABASE_URL = $env:MIGRATION_DATABASE_URL
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

### Verification Executed
- Applied cleanly to both `customer360` and `customer360_test` (`0002_phase2_rls_and_security (head)`).
- Fresh disposable DB (`c360_mig_test_*`) tested end-to-end: `upgrade head` → idempotent `upgrade head` → verify 18 tables → `downgrade base` → verify clean drop → `upgrade head` → drop disposable DB.
