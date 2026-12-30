# Phase 12 — Pre-Deployment Hardening & Gate Report

> **Date:** 2026-12-30  
> **Branch:** `main`  
> **Baseline Commit:** `adbed11` (Phase 11 Frontend ML Intelligence & Monitoring UI)  
> **Outcome:** **All local pre-deployment gates PASSED.** Live cloud deployment awaits user authorization to push `main` to `origin` (`https://github.com/sandip4518/Customer-360.git`) and connect Render/Vercel/Managed PostgreSQL 17 accounts.

---

## 1. Local Hardening Changes

1. **Automated Retention Cleanup (`backend/scripts/maintenance.py`):**
   - Added `purge-retention` subcommand (**dry-run by default**; mutates only with `--execute`).
   - Deletes expired `refresh_tokens` past `--token-grace-days` (default `7` days past expiry).
   - For organizations with `retention_days IS NOT NULL`, identifies `inactive`/`archived` customers whose `GREATEST(COALESCE(last_activity_at, first_seen_at), updated_at)` is older than `retention_days` and scrubs structured PII using the shared `scrub_customer_structured_pii()` helper extracted in `backend/app/services/privacy_service.py` (preserving financial/analytics aggregates and logging PII-free `customer.retention_anonymized` audit events).
   - Tested in `backend/tests/integration/test_phase10_scripts.py` (`test_maintenance_purge_retention_dry_run_and_execute`).
2. **Scikit-learn 1.10 Deprecation Cleanup (`ml/customer360_ml/`):**
   - Updated `LogisticRegression(C=cfg.c_reg)` -> `alpha=1.0 / cfg.c_reg` (with `c_reg <= 0` guard) in `churn/classifier.py` and `propensity/classifier.py`.
   - Eliminated all `FutureWarning`s in `ml/` (`5` -> `0`) and backend ML inference tests (`6` -> `0`).
3. **CSP `'unsafe-inline'` Audit Finding (`frontend/vercel.json`):**
   - Audited `frontend/src/` and found `100+` inline `style={{...}}` objects across `20+` existing TSX files (not `4` as noted in an earlier estimate).
   - Intentionally kept `style-src 'self' 'unsafe-inline'` in `frontend/vercel.json` rather than risking a wide unrelated visual refactor; documented accurately in [PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md](PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md).

---

## 2. Pre-Deployment Verification Gate Results

| Check / Suite | Exact Result |
|---|---|
| Backend Ruff lint (`app tests alembic scripts`) | `All checks passed!` |
| Backend Ruff format check | `161 files already formatted` |
| Backend strict Mypy (`app scripts/maintenance.py scripts/seed_demo.py`) | `Success: no issues found in 108 source files` |
| Backend full pytest + coverage | **`167 passed, 0 failed, 2 warnings, 89% coverage`** (`9,659` stmts, `1,063` missed; `privacy_service.py`: `99%`; `220.02s`) |
| `ml/` pytest | **`30 passed, 0 warnings`** (`3.59s`) |
| `data-engine/` pytest | **`7 passed`** (`0.58s`) |
| Phase 0 foundation pytest (`tests/`) | **`9 passed, 1 skipped`** (`8.98s`) |
| Frontend `tsc -p tsconfig.app.json --noEmit` | Exit `0` (`0` errors) *(verified at `adbed11`; zero frontend files modified in Phase 12)* |
| Frontend ESLint & Vitest | `0` warnings, **`11/11` files, `48/48` tests passed** *(verified at `adbed11`; zero frontend files modified in Phase 12)* |
| Dependency audits | `npm.cmd audit`: **`found 0 vulnerabilities`** \| `pip-audit`: **`No known vulnerabilities found`** (3 local editable pkgs skipped) |
| Rebuilt Docker image (`customer360-backend:local`) | Built in `39s` (cached lockfile); smoke-tested as `uid=999(app)`: `maintenance.py --help` lists all 3 subcommands, `/health/live` `200`, `/health/ready` `200`, `/docs` `404`, `/openapi.json` `404` |
| Databases | Verified post-test cleanliness via `verify_dbs_phase10.py` (see final report) |
| Workstation deploy CLIs | `docker` installed; `gh`, `vercel`, and `render` CLIs **not** installed |
| Git remote | `origin` -> `https://github.com/sandip4518/Customer-360.git` (**not pushed**) |

---

## 3. Remaining External Actions Before Going Live

1. Authorize and run `git push origin main` to trigger `.github/workflows/ci.yml`.
2. Provision Managed PostgreSQL 17, run `bootstrap_db_roles.py` and `alembic upgrade head`.
3. Deploy backend Docker service via `render.yaml` and frontend SPA via `frontend/vercel.json` (narrowing `connect-src` to the exact Render API origin).
4. Execute post-deploy live smoke tests, schedule `maintenance.py` jobs, and run a PITR restore drill before onboarding real customer personal data.
