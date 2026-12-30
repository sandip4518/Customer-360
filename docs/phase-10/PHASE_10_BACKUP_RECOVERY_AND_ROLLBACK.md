# Phase 10 — Backup, Recovery, Maintenance & Rollback Guide

> **Applies to:** Customer 360 modular monolith deployed on Render + Vercel + Managed PostgreSQL 17.

---

## 1. Automated Maintenance Schedule (`backend/scripts/maintenance.py`)

Run these jobs on a schedule (e.g., Render Cron Jobs or GitHub/external scheduler):

| Frequency | Command | DB Role Required | Purpose |
|---|---|---|---|
| Daily | `python backend/scripts/maintenance.py purge-rate-limits` | Runtime (`DATABASE_URL`) | Deletes expired rows from `rate_limit_buckets` (`DELETE` is explicitly granted to `customer360_app` only for housekeeping/membership/staging retry tables) |
| Daily (and after large CSV/XLSX imports) | `python backend/scripts/maintenance.py analyze-tables` | Admin/Owner (`MIGRATION_DATABASE_URL`) | Runs `ANALYZE` across all 22 core tenant/analytics/audit tables to avoid stale planner statistics (Phase 9 measured a `43×` latency cliff on `analytics_overview` without fresh stats) |

---

## 2. Backup Strategy (Managed PostgreSQL 17)

1. Enable **automated daily snapshots** (minimum 7–30 day retention) and **Point-in-Time Recovery (PITR)** on the Managed PostgreSQL 17 instance.
2. Perform an explicit logical dump before any risky schema migration:

   ```bash
   pg_dump --format=custom --no-owner --no-acl "$MIGRATION_DATABASE_URL" -f "customer360_pre_migration_$(date -u +%Y%m%dT%H%M%SZ).dump"
   ```

3. Encrypt backups at rest (managed provider AES-256 default) and store any exported dumps outside the web server and outside Git.
4. Keep backups scoped to compliance/retention requirements; remember that restoring a pre-anonymization backup may reintroduce scrubbed `FR-049` customer PII, so re-apply recorded anonymization requests (`audit_logs` action `customer.pii_anonymized`) after any PITR restore.

---

## 3. Restore Drill Checklist *(Execute Before Real Customer Onboarding)*

1. Provision an isolated disposable PostgreSQL 17 database (`customer360_restore_drill`).
2. Restore the latest snapshot or `pg_dump` archive via `pg_restore --no-owner --no-acl --dbname="$RESTORE_ADMIN_URL" backup.dump`.
3. Re-run `backend/scripts/bootstrap_db_roles.py` to recreate/verify the restricted `customer360_app` role (`NOSUPERUSER`, `NOBYPASSRLS`).
4. Verify Alembic revision (`alembic current` -> `0013_phase9_db_privileges`), table count (`33`), and forced RLS count (`28`).
5. Run `python backend/scripts/maintenance.py analyze-tables`.
6. Point a staging API instance at the restored database and verify `/health/ready`, login, cross-tenant RLS isolation, and analytics counts.
7. Record the measured Recovery Time Objective (RTO) and Recovery Point Objective (RPO), then destroy the temporary restore database.

---

## 4. Rollback Procedures

### A. Frontend (Vercel)
- Open the Vercel project Deployments tab, select the last verified production deployment, and click **Instant Rollback** (zero rebuild wait).

### B. Backend Application (Render)
- Open the Render Web Service Events/Deploys tab and redeploy the previous verified Docker image / commit SHA.
- Because `backend/Dockerfile` builds deterministically from `backend/requirements.lock`, rollbacks restore exact Python package versions.

### C. Database Migrations (Alembic)
- **Prefer forward-fix migrations** in production for any schema change that has already received live writes.
- Use `alembic downgrade <previous_rev>` **only** after confirming the migration is reversible and no incompatible production data would be lost (or restore from the pre-migration `pg_dump` / PITR snapshot).
- After any rollback affecting database schema or row counts, re-run `python backend/scripts/maintenance.py analyze-tables` and re-run the post-deploy smoke checklist in [PHASE_10_DEPLOYMENT_RUNBOOK.md](PHASE_10_DEPLOYMENT_RUNBOOK.md).

---

## 5. Incident & Breach Response Baseline

1. **Contain:** Revoke affected refresh-token families / suspend compromised memberships via organization admin endpoints; rotate `JWT_SECRET_KEY` (forces re-authentication of all active access tokens) and rotate DB passwords if leaked.
2. **Preserve evidence:** Export relevant `audit_logs` entries (append-only, sanitized) and JSON request logs correlated by `X-Request-ID`. Do **not** alter or delete audit rows.
3. **Assess & notify:** Determine affected tenants, records, and regulatory timelines (e.g., **CERT-In 2022** 6-hour incident reporting window where legally applicable in India). Follow counsel-approved customer notification procedures.
