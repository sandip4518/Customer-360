# Phase 12 — Pre-Deployment Checklist & Live Go-Live Gate

> **Repository:** `Customer-360` (`origin`: `https://github.com/sandip4518/Customer-360.git`)  
> **Target Stack:** GitHub Actions CI + Managed PostgreSQL 17 + Render (Docker API) + Vercel (React SPA)

---

## 1. Automated Local Pre-Deployment Gate

All items below must pass locally **before** pushing to GitHub or triggering a cloud deployment:

- [x] Backend Ruff lint & format clean (`app`, `tests`, `alembic`, `scripts`).
- [x] Backend strict Mypy clean (`app`, `scripts/maintenance.py`, `scripts/seed_demo.py`).
- [x] Backend full pytest suite + coverage green against restricted `customer360_app` role on PG 17 (`167 passed, 0 failed, 89% cov`, including `FR-049` privacy & `maintenance.py purge-retention`).
- [x] `ml/` pytest green (`30 passed, 0 warnings` after `C` -> `alpha` migration).
- [x] `data-engine/` pytest green (`7 passed`).
- [x] Phase 0 foundation pytest green (`9 passed, 1 skipped`).
- [x] Frontend `tsc -p tsconfig.app.json --noEmit`, ESLint (`0` warnings), Vitest (`11/11` files, `48/48` tests), and `vite build` green *(unchanged since `adbed11`)*.
- [x] Dependency audits clean: `npm.cmd audit` (`0 vulnerabilities`) and `pip-audit` (`0 known vulnerabilities`).
- [x] `scripts/validate_docs.py --include-report` passes (`0 FAIL`, `0` secret patterns).
- [x] Production Docker image (`customer360-backend:local`) rebuilt (`39s`) and smoke-tested under `APP_ENV=production` as non-root `uid=999(app)`.
- [x] Both local databases (`customer360` and `customer360_test`) clean at `0013_phase9_db_privileges`, `33` tables, `28` forced RLS, zero leftover test/synthetic data.

---

## 2. Live Go-Live Steps (Requires User Cloud Accounts & Authorization)

> **CLI status verified on workstation:** `docker` installed; `gh`, `vercel`, and `render` CLIs are **not** installed.

1. **Push branch & verify CI:**
   ```powershell
   git push origin main
   ```
   Confirm all 3 jobs in `.github/workflows/ci.yml` pass on GitHub Actions (`backend`, `ml-data-engine-docs`, `frontend`).
2. **Provision Managed PostgreSQL 17:**
   - Enable automated daily backups and PITR (same region as Render API).
   - Run `backend/scripts/bootstrap_db_roles.py` using admin credentials to create `customer360_app` (`NOSUPERUSER`, `NOBYPASSRLS`).
   - Run `alembic upgrade head` using `ALEMBIC_DATABASE_URL` (head: `0013_phase9_db_privileges`).
3. **Deploy Backend on Render (`render.yaml`):**
   - Set **Docker Context = `.`** and **Dockerfile Path = `./backend/Dockerfile`**.
   - Provide `DATABASE_URL` (restricted `customer360_app` + `?sslmode=require`), `CORS_ALLOWED_ORIGINS` (exact Vercel origin), `TRUSTED_PROXY_CIDRS` (exact Render proxy CIDR(s)), and let Render generate `JWT_SECRET_KEY`.
   - Do **not** set `MIGRATION_DATABASE_URL` on the runtime container.
   - Verify `/health/live`, `/health/ready`, `/docs` `404`, and CORS `OPTIONS` preflight with `Idempotency-Key`.
4. **Deploy Frontend on Vercel (`frontend/vercel.json`):**
   - Set **Root Directory = `frontend`**, Build Command = `npx tsc -p tsconfig.app.json --noEmit && npx vite build`, Output Directory = `dist`.
   - Set `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`.
   - Narrow `Content-Security-Policy` `connect-src` in `frontend/vercel.json` from `https:` to `https://<your-render-service>.onrender.com`.
   - Note: `style-src 'self' 'unsafe-inline'` remains required until existing inline `style={{...}}` objects across 20+ React files are migrated to CSS classes.
5. **Post-Deploy Verification & Operations:**
   - Run the smoke checklist in [PHASE_10_DEPLOYMENT_RUNBOOK.md](../phase-10/PHASE_10_DEPLOYMENT_RUNBOOK.md) §5.
   - Schedule `python scripts/maintenance.py purge-rate-limits`, `analyze-tables`, and `purge-retention` (run dry-run first, then review before `--execute`).
   - Complete a PITR restore drill before onboarding real customer personal data.
