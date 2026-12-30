# Phase 10 — Deployment Runbook (Vercel + Render + Managed PostgreSQL 17)

> **Status:** Local configuration artifacts are complete and locally validated. **No live cloud deployment has been performed.** Do not commit secrets to Git.

---

## 1. Target Topology

| Layer | Platform | Repository Artifact | Notes |
|---|---|---|---|
| Frontend SPA | Vercel | `frontend/vercel.json` | React 19 + Vite build (`dist/`), SPA fallback rewrite, security headers + CSP |
| Backend API | Render (Docker Web Service) | `backend/Dockerfile`, `render.yaml`, `.dockerignore` | Repo-root Docker build context, non-root `app` user, `/health/live` probe |
| Database | Managed PostgreSQL 17 | `backend/alembic/`, `backend/scripts/bootstrap_db_roles.py` | TLS required (`?sslmode=require`), separate admin vs. restricted `customer360_app` runtime role |
| CI Pipeline | GitHub Actions | `.github/workflows/ci.yml` | Backend + PG 17 service, ML/data-engine/Phase 0/docs, Frontend checks & audits |

---

## 2. Database Provisioning & Least-Privilege Role Bootstrap

1. Provision a **Managed PostgreSQL 17** database (e.g., via `render.yaml` `customer360-db` or another managed PG 17 provider) in the same region as the Render web service.
2. Enable **automated daily backups** and **Point-in-Time Recovery (PITR)** where supported by the chosen plan.
3. From a trusted admin shell (never inside the runtime web service env), bootstrap the restricted runtime role (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOBYPASSRLS`):

   ```bash
   export MIGRATION_DATABASE_URL="postgresql+psycopg://<admin_user>:<admin_password>@<host>:5432/customer360?sslmode=require"
   export APP_DB_USER="customer360_app"
   export APP_DB_PASSWORD="<generate-strong-random-password-min-24-chars>"
   export APP_DB_NAME="customer360"
   python backend/scripts/bootstrap_db_roles.py
   ```

4. Apply all Alembic migrations as the admin/migration owner (note `backend/alembic/env.py` reads `ALEMBIC_DATABASE_URL`):

   ```bash
   cd backend
   export ALEMBIC_DATABASE_URL="$MIGRATION_DATABASE_URL"
   alembic upgrade head
   alembic current
   ```

   Expected head: `0013_phase9_db_privileges` (33 tables, 28 forced-RLS tenant tables, 5 seeded roles).

5. Verify that `customer360_app` has `rolsuper = false` and `rolbypassrls = false`:

   ```sql
   SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'customer360_app';
   ```

---

## 3. Backend Deployment (Render Docker Web Service)

1. Connect the Git repository to Render and point the Blueprint to `render.yaml` (or create a Docker Web Service manually with **Docker Context = `.`** and **Dockerfile Path = `./backend/Dockerfile`**).
2. Configure the following required environment variables (do **not** set `MIGRATION_DATABASE_URL` on the runtime container):

   | Variable | Value / Source |
   |---|---|
   | `APP_ENV` | `production` |
   | `DEBUG` | `false` |
   | `LOG_LEVEL` | `INFO` |
   | `OPENAPI_ENABLED` | `false` |
   | `HSTS_ENABLED` | `true` |
   | `RATE_LIMIT_ENABLED` | `true` |
   | `RATE_LIMIT_BACKEND` | `postgres` |
   | `TRUST_PROXY_HEADERS` | `true` |
   | `TRUSTED_PROXY_CIDRS` | Exact CIDR(s) of Render's ingress/proxy hops (required before trusting `X-Forwarded-For`) |
   | `CORS_ALLOWED_ORIGINS` | Exact Vercel HTTPS origin (e.g., `https://<your-app>.vercel.app`), **no wildcard `*`** |
   | `CORS_ALLOW_CREDENTIALS` | `true` |
   | `DATABASE_URL` | `postgresql+psycopg://customer360_app:<password>@<host>:5432/customer360?sslmode=require` |
   | `JWT_SECRET_KEY` | Auto-generated random secret (`>= 32` bytes; `generateValue: true` in `render.yaml`) |
   | `EXPOSE_INVITATION_TOKEN_FOR_DEV` | `false` |
   | `INGESTION_STORAGE_DIR` | `/app/var/uploads` |
   | `ML_ARTIFACTS_DIR` | `/app/var/ml_artifacts` |

3. Set the Render health check path to `/health/live`.
4. **Storage caveat:** Ephemeral container disk resets on redeploy and is not shared across multiple replicas. Before scaling horizontally or persisting user uploads/ML artifacts long-term, migrate both directories to S3-compatible object storage (`SEC-015` / `SEC-019`).

---

## 4. Frontend Deployment (Vercel)

1. Import the repository into Vercel with **Root Directory = `frontend`**.
2. Configure Build Command = `npx tsc -p tsconfig.app.json --noEmit && npx vite build` and Output Directory = `dist`.
3. Set `VITE_API_BASE_URL` to the deployed Render API base URL including `/api/v1` (e.g., `https://customer360-api.onrender.com/api/v1`).
4. **Narrow the CSP before production traffic:** Edit `frontend/vercel.json` and replace `connect-src 'self' https:;` with `connect-src 'self' https://<your-render-api-domain>;` so the SPA can only call the approved API origin.
5. Note that `style-src 'self' 'unsafe-inline'` is currently required for the 4 inline style objects in React components. Remove `'unsafe-inline'` only after refactoring those styles to CSS classes.

---

## 5. Post-Deploy Verification Smoke Checklist

Run immediately after deploying both services:

1. `GET https://<api>/health/live` -> `200 {"status": "alive", ...}` + security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Strict-Transport-Security`, `Content-Security-Policy`).
2. `GET https://<api>/health/ready` -> `200 {"status": "ready", "database": "connected"}`.
3. `GET https://<api>/docs` & `/openapi.json` -> `404` (disabled in production).
4. `OPTIONS https://<api>/api/v1/auth/login` with `Origin: https://<vercel-app>` and `Access-Control-Request-Headers: Authorization,Content-Type,Idempotency-Key` -> `200` with exact `Access-Control-Allow-Origin` and `Idempotency-Key` allowed.
5. Register/login (or demo account login), verify customer search, upload/idempotency test, analytics overview, and logout refresh revocation.
6. Confirm rate limiting returns `429` with `Retry-After` on repeated failed logins.
7. Confirm structured JSON logs omit secrets, cookies, tokens, and PII.

---

## 6. Deferred Commercial SaaS GA Items

The following items are intentionally out of scope for the portfolio/RC release and tracked honestly before commercial customer onboarding:

- `SEC-007` async `202` email-verification signup & password-reset flows (requires transactional email provider).
- `SEC-011` `HttpOnly; Secure; SameSite` refresh-token cookies (alternative to session-scoped JS storage when sharing eTLD+1 domain).
- `SEC-015` S3/object storage + antivirus scanning (`ClamAV`/cloud scan) for uploaded CSV/XLSX files.
- `SEC-019` non-pickle ML serialization (`skops`/`ONNX`) & object storage for model artifacts.
- External DAST / penetration test and formal **India DPDP Act 2023** / **CERT-In 2022** legal counsel review.
