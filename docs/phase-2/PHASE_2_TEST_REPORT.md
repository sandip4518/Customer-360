# Phase 2 Test & Verification Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Validation Date:** 2026-12-22  
**Python Runtime:** `Python 3.12.10` (`backend/.venv`)  
**PostgreSQL:** `PostgreSQL 17.12` (Docker Compose, host port `5433->5432`)  
**Runtime DB Role Verified:** `customer360_app` (`rolsuper=False`, `rolbypassrls=False`, `rolcreatedb=False`, `rolcreaterole=False`)

---

## 1. Execution Summary

| Suite / Check | Status | Actual Result |
|---|---|---|
| Full backend pytest suite (`pytest -v --cov=app`) | PASS | `53 passed, 0 failed, 0 skipped, 2 warnings in 23.17s` |
| Code coverage (`pytest --cov=app --cov-report=term-missing`) | PASS | **92%** (`1572` statements, `124` missed) |
| Ruff lint (`ruff check .`) | PASS | `All checks passed!` (exit `0`) |
| Ruff format (`ruff format --check .`) | PASS | `55 files already formatted` (exit `0`) |
| Type checking (`mypy app`) | PASS | `Success: no issues found in 36 source files` (exit `0`) |
| Alembic upgrade (`customer360` & `customer360_test`) | PASS | Both databases at `0002_phase2_rls_and_security (head)` |
| Fresh disposable DB migration test | PASS | `c360_mig_test_*`: `upgrade head` → idempotent `upgrade head` → `downgrade base` → `upgrade head` → dropped cleanly |
| RLS forced check (15 tenant tables) | PASS | `relrowsecurity=True` and `relforcerowsecurity=True` on all 15 tenant tables |
| Cross-tenant API isolation | PASS | Org A blocked (`403`) from reading/modifying/inviting/revoking/deleting/auditing Org B |
| Cross-tenant RLS & pool-reuse test | PASS | `pool_size=1` connection reuse clears context; missing/spoofed context returns 0 rows / rejects writes; composite FK rejects cross-org order; `audit_logs` `UPDATE`/`DELETE` denied |
| Concurrent refresh-token race | PASS | 2 concurrent refresh threads returned `[200, 401]` |
| Refresh-token reuse detection | PASS | Reusing rotated token returns `401 REFRESH_TOKEN_REUSED` and revokes entire family |

---

## 2. Coverage Summary (92% Overall)

| Module | Stmts | Miss | Cover |
|---|---:|---:|---:|
| `app/api/dependencies.py` | 37 | 2 | 95% |
| `app/api/v1/endpoints/auth.py` | 26 | 1 | 96% |
| `app/api/v1/endpoints/health.py` | 23 | 0 | 100% |
| `app/api/v1/endpoints/organizations.py` | 55 | 2 | 96% |
| `app/api/v1/router.py` | 8 | 0 | 100% |
| `app/core/config.py` | 139 | 16 | 88% |
| `app/core/exceptions.py` | 56 | 1 | 98% |
| `app/core/logging.py` | 60 | 4 | 93% |
| `app/core/middleware.py` | 28 | 0 | 100% |
| `app/core/permissions.py` | 30 | 0 | 100% |
| `app/core/security.py` | 80 | 6 | 92% |
| `app/db/*` (`base`, `session`, `tenant`) | 52 | 0 | 100% |
| `app/main.py` | 40 | 0 | 100% |
| `app/models/*` (all 18 tables) | 304 | 0 | 100% |
| `app/schemas/*` | 187 | 12 | 94% |
| `app/services/audit.py` | 29 | 3 | 90% |
| `app/services/auth.py` | 155 | 26 | 83% |
| `app/services/authorization.py` | 48 | 1 | 98% |
| `app/services/organization.py` | 215 | 50 | 77% |
| **TOTAL** | **1572** | **124** | **92%** |

*Notable untested defensive branches:* Invitation reject endpoint, existing-user invitation acceptance branch, Argon2id transparent rehash branch, and rare validator fallback branches in `config.py`/`schemas/`.

---

## 3. Issues Discovered & Fixed

1. **PostgreSQL RLS `RETURNING` on global NULL-org `audit_logs` inserts:** Switched `record_audit_event()` to explicit Core `INSERT` without `RETURNING` so global pre-org auth events (`organization_id IS NULL`) stay write-only and unreadable by tenants, and added `set_security_context()` on refresh-token reuse/logout paths.
2. **Post-commit `session.refresh(org)` under transaction-local RLS:** `commit()` cleared `app.current_org_id` as designed; moved `session.refresh(org)` before `session.commit()` inside the active tenant context.
3. **Restricted runtime role lacks `CREATE` on `public`:** Updated Phase 1 isolation test (`test_session_data_does_not_leak_across_tests_write`) to use a `TEMP` table rather than creating a permanent table in `public`.
4. **Ruff / mypy minor fixes:** Added `perm_set: set[str] = set()` annotations in `app/services/auth.py`, sorted imports across `app/models/`, wrapped 7 long lines, formatted 10 files.

---

## 4. Non-Blocking Warnings

1. `StarletteDeprecationWarning`: `Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (upstream notice).
2. `UnsupportedFieldAttributeWarning` from Pydantic schema generation on `concurrent_refresh` thread execution (cosmetic warning inside FastAPI/Pydantic internals).
