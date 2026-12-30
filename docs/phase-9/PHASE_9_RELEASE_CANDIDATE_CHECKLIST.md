# Phase 9 — Stage 9: Release Candidate Checklist

> **Release Candidate Decision:** **`CONDITIONALLY READY`** *(documented non-blocking gaps & Phase 10 deployment-dependent checks below)*  
> **Evaluated Baseline:** `main` @ `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` + uncommitted Phase 9 Stages 1–9 hardening  
> **Alembic Head:** `0013_phase9_db_privileges` (`33` tables, `28` forced RLS)

---

## Release Gate Checklist

| Category | Gate Item | Status | Evidence / Notes |
|---|---|:---:|---|
| Environment | Reproducible local setup (`.env.example`, `backend/.env.example`, `docker-compose.yml`) | PASS | Env templates updated with rate-limit, proxy, HSTS, OpenAPI settings |
| Secrets | Zero committed secrets or hardcoded DB credentials | PASS | `validate_docs.py` secret scan clean + `test_security_baseline.py` passed |
| Migrations | Sequential Alembic upgrade `base -> head` & `0012`/`0013` round-trips | PASS | `test_migrations.py` `9/9` passed on throwaway DBs |
| DB Security | Non-superuser `customer360_app`, `28/28` forced RLS, composite FKs, `DELETE` revocations | PASS | Migration `0013_phase9_db_privileges` + `test_security_authorization_matrix.py` |
| Auth & API | Rate limiting (`429` + `Retry-After`), security headers (`200`–`500`), CORS `Idempotency-Key`, dummy Argon2id, generic `409` register | PASS | `SEC-001`, `SEC-002`, `SEC-003`, `SEC-006`, `SEC-007`, `SEC-013` |
| Dependencies | `npm.cmd audit` = `0 vulnerabilities`; `pip-audit 2.10.1` = `0 known vulnerabilities`; `requirements.lock` refreshed | PASS | `SEC-004`, `SEC-005`, `SEC-017` remediated/verified |
| Logging & Uploads | Recursive `dict`/`list`/`tuple` redaction, XLSX entry cap, full CSV NUL scan, pre-`resolve()` symlink checks | PASS | `SEC-008`, `SEC-009`, `SEC-010`, `SEC-018`, `SEC-019` |
| Backend Tests | Full pytest (`162` tests, `89%` coverage) + Ruff + strict Mypy | PASS* | `161/162` in full run + `14/14` targeted re-run after `alembic/env.py` `disable_existing_loggers=False` fix |
| ML & Data Engine | `ml` pytest + `data-engine` pytest | PASS | ML `30 passed, 5 warnings`; `data-engine` `7 passed` |
| Frontend | TypeScript, ESLint, Vitest (`5.1.2`), Vite production build | PASS | `0` TS errors, `0` ESLint errors/warnings, `10/10` files (`43` tests), build clean |
| Browser Smoke | Live Chromium `1366×768` & `390×844` vs `uvicorn` + `vite preview` | PASS | `11/11` assertions `true`, `0` console/page/`5xx` errors, `5/5` `overflow: false` |
| Performance | Repeatable benchmarks (`500` & `2k`) + `GROUPING SETS` optimization | PASS | `campaign_summary` `2k` median `-26.6%`; `ANALYZE` cliff documented |
| Documentation | `SECURITY.md`, `API_SPECIFICATION.md`, `README.md`, `main.py` synced + link validation | PASS | Verified via `validate_docs.py --include-report` |
| Prod Deployment | Vercel/Render TLS, deployed CSP headers, `TRUSTED_PROXY_CIDRS`, backups/PITR, alerting | DEFERRED (Phase 10) | Not deployed yet |
| Commercial GA | `HttpOnly` refresh cookies (`SEC-011`), `202` email-verification signup (`SEC-007`), AV scanning & object storage (`SEC-015`/`SEC-019`), DPDP legal review, external DAST | DEFERRED (GA) | Documented transparently |
| Git & Push | No unapproved commit, no GitHub push, `frontend/tsconfig.app.tsbuildinfo` untouched | PASS | Local only; uncommitted |
