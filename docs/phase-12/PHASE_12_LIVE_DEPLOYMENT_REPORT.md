# Phase 12 — Live Deployment Report (Vercel + Render + Managed PostgreSQL 17)

> **Date:** 2026-12-30  
> **Repository:** `https://github.com/sandip4518/Customer-360` (`main`)  
> **Status:** **LIVE on Free Tier (`$0/month`).** All production health, security-header, CORS, and SPA smoke checks passed.

---

## 1. Live Production Endpoints & Infrastructure

| Component | Platform / Plan | Live Endpoint / Identifier | Status |
|---|---|---|---|
| **Frontend SPA** | Vercel (`Hobby`, `$0/mo`, Root `frontend`) | https://customer-360-five.vercel.app | **Live** (`24s` build) |
| **Backend API** | Render Docker Web Service (`Free`, `$0/mo`, Oregon, `0.1 CPU / 512 MB`) | https://customer360-api-8y5f.onrender.com | **Live** (`dep-dcqegbbl550s73bhvmr0`, commit `935e8a0`) |
| **Database** | Render Managed PostgreSQL 17 (`Free`, `$0/mo`, Oregon, `1 GB`) | `customer360-db` / db `customer360_zhi0` / host `dpg-dcqe48v40ujc73and3gg-a:5432` | **Available** *(expires **2027-01-29** unless upgraded)* |

> **Free-tier operational caveats:** Render Free web services spin down after inactivity (first request wakes slowly) and have ephemeral local disk (`var/uploads`, `var/ml_artifacts`). Render Free PostgreSQL databases expire **January 29, 2027**.

---

## 2. Database Bootstrap & Verification (No Secrets Recorded)

- Restricted runtime role bootstrapped via `backend/scripts/bootstrap_db_roles.py` (`customer360_app`).
- Alembic migrations applied cleanly from empty DB through **`0013_phase9_db_privileges`** (`0001` -> `0013`).
- Verified directly against `customer360_zhi0`:
  - `alembic_version`: **`0013_phase9_db_privileges`**
  - `tables`: **`33`**
  - `forced_rls`: **`28`**
  - `roles`: **`5`**
  - `customer360_app`: **`rolsuper=False`, `rolbypassrls=False`**
- Zero synthetic customer or demo rows were seeded into the live production database.

---

## 3. Issues Diagnosed & Fixed During Live Rollout

1. **GitHub Actions CI `RATE_LIMIT_BACKEND: memory` override (`8a03273`):**
   - Removed `RATE_LIMIT_BACKEND: memory` from `.github/workflows/ci.yml` so `test_staging_defaults_and_unsafe_overrides_rejected` reads the `"postgres"` default. Updated `render.yaml` to `plan: free`.
2. **SQLAlchemy `psycopg2` import error on Render startup (`dep-dcqeaj7lot8c7382t5ag` -> fixed in `935e8a0`):**
   - Render emitted `postgresql://` / `postgres://`, causing SQLAlchemy to load `psycopg2` instead of installed `psycopg` (v3).
   - Fixed `_validate_postgres_url()` in `backend/app/core/config.py` to normalize `postgres://` and `postgresql://` to `postgresql+psycopg://` (verified by unit test `test_database_url_normalizes_postgres_schemes_to_psycopg3`).
   - Narrowed `Content-Security-Policy` `connect-src` in `frontend/vercel.json` to `https://customer360-api-8y5f.onrender.com`.
3. **GitHub Actions CI `APP_ENV` isolation (`3357850`):**
   - `test_valid_settings_load_and_normalize` inherited `APP_ENV=test` from `.github/workflows/ci.yml`. Added `monkeypatch.delenv("APP_ENV", raising=False)` in `backend/tests/unit/test_config.py`.
   - Verified in **`Customer 360 CI #5`** (`https://github.com/sandip4518/Customer-360/actions/runs/52741599987`, **`Success`**, `4m 25s`):
     - `Backend (Lint, Typecheck, Tests, Audit)`: **`Success`** (`4m 17s`)
     - `ML, Data Engine, Phase 0 & Docs Validation`: **`Success`** (`44s`)
     - `Frontend (Typecheck, Lint, Test, Build, Audit)`: **`Success`** (`27s`)
4. **CORS alignment (`dep-dcqegbbl550s73bhvmr0`):**
   - Updated Render `CORS_ALLOWED_ORIGINS` from placeholder `https://customer-360.vercel.app` to exact live origin **`https://customer-360-five.vercel.app`**.

---

## 4. Live Post-Deploy Smoke Verification Results

| Probe | Exact Result |
|---|---|
| `GET https://customer360-api-8y5f.onrender.com/health/live` | **`200`** `{"status":"alive","service":"Customer 360"}` + `HSTS`, strict API `CSP`, `XCTO: nosniff`, `XFO: DENY` |
| `GET https://customer360-api-8y5f.onrender.com/health/ready` | **`200`** `{"status":"ready","database":"connected"}` + same security headers |
| `GET /docs`, `/openapi.json`, `/redoc` | **`404`** + `HSTS`, `XFO: DENY`, `XCTO: nosniff` |
| `OPTIONS /api/v1/auth/login` (`Origin: https://customer-360-five.vercel.app`) | **`200`** `ACAO: https://customer-360-five.vercel.app`, `ACAC: true` |
| `OPTIONS /api/v1/ingestion/upload` (`Idempotency-Key`) | **`200`** `Idempotency-Key` allowed in `ACAH` |
| `OPTIONS /api/v1/auth/login` (`Origin: https://evil.example.com`) | **`400`** `ACAO: None` (rejected) |
| `GET /api/v1/customers` (unauthenticated) | **`401`** + `HSTS`, `X-Request-ID`, `nosniff` |
| `GET https://customer-360-five.vercel.app/` & `/login` | **`200`**, `CSP` (`connect-src 'self' https://customer360-api-8y5f.onrender.com`), `HSTS`, `nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy` |
| Live Chrome `/login` -> `/register` SPA check | Rendered cleanly, **`0` console errors**, **`0` failed app requests** (one unrelated browser-extension stylesheet blocked; no forms submitted) |

---

## 5. Open Follow-Up Actions

1. **Rotate `customer360_admin` password** on Render (`customer360-db` -> Reset Password) because the initial admin connection URL was pasted in chat during setup.
2. **Verify `DATABASE_URL` user on Render** connects as restricted `customer360_app` (not `customer360_admin`) so forced PostgreSQL RLS is enforced at runtime.
3. **Upgrade or migrate DB before `2027-01-29`**, run a PITR restore drill, schedule `maintenance.py` jobs, and address commercial SaaS GA deferrals (`SEC-007`, `SEC-011`, `SEC-015`, `SEC-019`, inline-style CSS cleanup, and DPDP Act 2023 legal review) before processing real customer personal data.
