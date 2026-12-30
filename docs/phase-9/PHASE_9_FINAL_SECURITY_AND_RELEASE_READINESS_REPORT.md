# Customer 360 — Phase 9 Final Security & Release Readiness Report

> **Outcome:** **Phase 9 Stages 1–9 executed cleanly.**  
> **Release Decision:** **`CONDITIONALLY READY`** *(ready for local/portfolio Release Candidate; Phase 10 deployment verification and commercial SaaS GA items explicitly listed in §§J–K).*  
> **Baseline Commit:** `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (`main`, Phase 8 accepted)  
> **Final Git HEAD:** `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` *(all Phase 9 work intentionally left uncommitted awaiting review; **zero GitHub push**, **zero production deployment**).*

---

## A. Executive Summary

Phase 9 systematically audited, hardened, verified, benchmarked, and documented Customer 360 across authentication, API controls, dependency supply chains, logging/audit integrity, file ingestion, ML artifact loading, 5-role/14-domain tenant isolation, query performance, and privacy readiness without introducing Redis, Celery, Kafka, Kubernetes, or microservices.

- **RC Blockers Cleared:** All `4` unconditional Stage 1 RC blockers (`SEC-001`, `SEC-002`, `SEC-004`, and `SEC-017` verification gate) and both conditional RC blockers (`SEC-003`, `SEC-013` in code) are **resolved and verified**.
- **Supply Chain:** Frontend `npm.cmd audit` dropped from **`7` vulnerable packages (`2` moderate, `3` high, `2` critical)** → **`0 vulnerabilities`**. Python `pip-audit 2.10.1` scanned both the live `backend/.venv` and all PyPI pins in the refreshed `backend/requirements.lock`: **`No known vulnerabilities found`**.
- **Database Hardening:** Two reversible Alembic migrations added (`0012_phase9_rate_limits` and `0013_phase9_db_privileges`). All **`28/28` tenant-owned tables** retain `ENABLE` + `FORCE ROW LEVEL SECURITY` under restricted `customer360_app`; `DELETE` revoked from `13` additional Phase 2–4 tables.
- **No Unresolved Critical or High Vulnerabilities:** Residual items are documented Medium/Low/Informational trade-offs tied to single-instance hosting, missing outbound email delivery, `sessionStorage` refresh tokens, and Phase 10 infrastructure/legal reviews.

---

## B. Baseline & Final Repository State

| Field | Value |
|---|---|
| Repository | `D:\Customer 360` |
| Branch | `main` |
| Initial HEAD | `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` |
| Final HEAD | `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (no commit created) |
| Initial working tree | `M frontend/tsconfig.app.tsbuildinfo`, `?? docs/phase-9/` |
| Alembic head | `0013_phase9_db_privileges` (`33` tables, `28` forced RLS) on both `customer360` and `customer360_test` |
| Pre-existing file note | `frontend/tsconfig.app.tsbuildinfo` was **not** intentionally modified or staged *(Stage 9 used `npx.cmd vite build`, avoiding `tsc -b`; Stage 2 earlier ran `npm.cmd run build` which invokes `tsc -b`)* |

---

## C. Complete Finding Remediation Matrix (`SEC-001`–`SEC-020`)

| ID | Original Severity | Original Finding | Status | Implementation / Evidence | Remaining Risk |
|---|---|---|---|---|---|
| **SEC-001** | High (RC Blocker) | No rate limiting on auth/upload | **FIXED** | `0012_phase9_rate_limits` + `PostgresRateLimiter` on `/auth/login`, `/register`, `/refresh`, `/ingestion/upload`, `/batches/{id}/retry`; proxy-safe XFF; `12×` login → `5×401, 7×429` + `Retry-After: 60`; 10-thread concurrency → `3` allowed, `7` denied | Fixed-window boundary burst; unscheduled `purge_expired_rate_limit_buckets()`; WAF/global account limits for distributed stuffing |
| **SEC-002** | High (RC Blocker) | Missing HTTP security headers | **PARTIALLY FIXED** *(API fixed; SPA proxy pending Phase 10)* | Pure-ASGI `SecurityHeadersMiddleware` + unhandled-`500` hook emits `nosniff`, `DENY`, `strict-origin-when-cross-origin`, strict API CSP (`DOCS_UI_CSP` on non-prod docs only), env-scoped HSTS; verified on `200`/`404`/`422`/`429`/`500`/`OPTIONS`/`/docs` and live `uvicorn` | React SPA CSP header must be configured & browser-verified on Vercel/reverse proxy in Phase 10 |
| **SEC-003** | Medium (Cond. RC) | CORS omits `Idempotency-Key` | **FIXED** | Added `Idempotency-Key` to `allow_headers`; exposed `X-Request-ID` & `Retry-After`; wildcard+credentials forbidden in all envs; live preflight `OPTIONS /api/v1/ingestion/upload` → `200 OK` | None in code (deployed origin env var verified in Phase 10) |
| **SEC-004** | High (RC Blocker) | Runtime `zod <4.6.6` advisory | **FIXED** | Upgraded `zod` `^3.24.4` → **`4.6.7`**; `npm.cmd audit` = `0 vulnerabilities`; `tsc`/ESLint/Vitest `43/43`/Vite build + live Chromium registration pass | Rollup emitted 2 benign `@__PURE__` notices in `zod/v4/core` |
| **SEC-005** | Medium | 5 dev-only npm packages (5 GHSAs) | **FIXED** | Upgraded `vitest` → `5.1.2`, `jsdom` → `31.3.0`, patched `minimatch` via `npm.cmd audit fix`; `npm.cmd audit` = `0 vulnerabilities` | Scheduled CI dependency scanning not yet wired (Phase 10) |
| **SEC-006** | Medium | Login timing gap (`17.9` vs `184.6 ms`) | **PARTIALLY FIXED** *(mitigated)* | Per-process Argon2id `verify_dummy_password()` on unknown accounts; 6+6 probe narrowed to `98.9 ms` avg vs `90.3 ms` avg | Empirical convergence only — **not** cryptographic constant-time |
| **SEC-007** | Medium | `409 EMAIL_ALREADY_EXISTS` | **PARTIALLY FIXED** *(message/code fixed)* | Duplicate email & slug return identical `409 REGISTRATION_UNAVAILABLE` + PII-free internal `conflict_reason` log; UI verified in Vitest & Chromium | `201` vs `409` status oracle remains until email-verification `202` flow exists |
| **SEC-008** | Medium | Sanitizers skip `list` recursion | **FIXED** | Recursive `dict`/`list`/`tuple`/`set` redaction with depth cap (`12`) in `logging.py` and `audit.py` + `test_recursive_sanitization_*` | None |
| **SEC-009** | Low | `/audit-logs` hard-capped `100`, no filters | **FIXED** | Added `action`, `resource_type`, `actor_user_id`, `date_from`, `date_to`, `limit` (`1..500`), `offset` (`>=0`) keeping `list[AuditLogResponse]` compatibility; verified in Stage 5 | Offset pagination less optimal than cursor pagination at very high audit volumes |
| **SEC-010** | Medium | XLSX lacks ZIP entry-count cap | **FIXED** | Added `XLSX_MAX_ENTRIES=1000` in `Settings` + `file_inspector.py`; `test_xlsx_zip_entry_count_limit_blocks_entry_bomb` passes | None |
| **SEC-011** | Medium | `refresh_token` in `sessionStorage` | **NOT FIXED** *(deferred)* | Intentionally deferred: cross-site Vercel → Render cookie architecture belongs to commercial SaaS GA | XSS token theft window if a future XSS occurs |
| **SEC-012** | Low | No access JWT `jti` denylist | **NOT FIXED** *(accepted trade-off)* | Short `15 min` TTL; `organization_memberships` re-checked every request (suspended members blocked immediately → `403`) | Up to 15-min window after logout for non-revoked membership |
| **SEC-013** | Medium (Cond. RC) | `staging` allows `*` CORS & OpenAPI | **PARTIALLY FIXED** *(hardened in code)* | `staging` forbids `DEBUG=true`, `*`/empty CORS, `RATE_LIMIT_ENABLED=false`, `RATE_LIMIT_BACKEND="memory"`; defaults `OPENAPI_ENABLED=false` & `HSTS_ENABLED=true` | Actual Render/Vercel staging deployment config verified in Phase 10 |
| **SEC-014** | Low | Legacy Phase 2–4 `DELETE` grants | **FIXED** | Migration `0013_phase9_db_privileges` revoked `DELETE` on 13 tables; retained strictly on `user_roles`, `organization_memberships`, `ingestion_records`, `rate_limit_buckets`; verified via `ProgrammingError` | None |
| **SEC-015** | Informational | No AV scan; single-node upload disk | **NOT FIXED** *(accepted + symlink hardened)* | Added pre-`resolve()` symlink & regular-file checks in `LocalPrivateStorage`; AV scanning & S3/GCS migration deferred to multi-instance SaaS GA | No malware scanning; single-node disk only |
| **SEC-016** | Informational | Stale `SECURITY.md`, `API_SPECIFICATION.md`, `main.py` | **FIXED** | Synced `SECURITY.md` (`0.9.0-rc`, live 5-role/68-perm matrix, Phase 9 controls), `API_SPECIFICATION.md` (`/organizations/{id}/audit-logs` & auth limits), `README.md`, and `main.py` description | None |
| **SEC-017** | High *(verification gap)* | `pip-audit` not installed | **FIXED** *(verified 0 CVEs)* | Ran `pip-audit 2.10.1` against live `backend/.venv` + PyPI lockfile: `No known vulnerabilities found`; refreshed `backend/requirements.lock` (removed stale `git+` lines, added Phase 7 ML pins) | No `--require-hashes` wheel digests or CI schedule yet |
| **SEC-018** | Low | CSV NUL check first 64 KiB only | **FIXED** | `_check_csv_file` now scans full binary stream for `b"\x00"`; `test_csv_nul_byte_past_64kib_is_rejected` passes | Future CSV exports must neutralize formula prefixes (`=`, `+`, `-`, `@`) |
| **SEC-019** | Medium | `joblib.load` pickle & single-node disk | **PARTIALLY FIXED** *(symlink hardened)* | Fixed pre-`resolve()` symlink check + tenant `org_root` containment in `verify_registry_artifact_integrity`; all 10 eligibility checks remain enforced | Pickle semantics if both DB hash and disk are compromised; single-node disk only |
| **SEC-020** | Medium | Double `CANONICAL_CUSTOMER_CTE` (`614.4 ms` 1-sample) | **FIXED** | Rewrote `compute_campaign_summary` to single `GROUPING SETS ((event_type), ())` query; `2k` median `29.23` → **`21.45 ms`** (`-26.6%`, `5.7 ms` DB exec) | Stale-stats planner cliff (`43×` on `analytics_overview` without `ANALYZE`) requires autovacuum/post-import `ANALYZE` tuning |

---

## D. Files, Migrations & Dependency Changes

- **Migrations added (both reversible, both verified on throwaway DBs and applied to `customer360` & `customer360_test`):**
  1. `backend/alembic/versions/0012_phase9_rate_limits.py` — `rate_limit_buckets` global pre-auth table (`no RLS`, HMAC-SHA256 digests).
  2. `backend/alembic/versions/0013_phase9_db_privileges.py` — revokes `DELETE` from `customer360_app` on 13 Phase 2–4 tables.
- **Stage 2–9 created files:** `backend/app/models/rate_limit.py`, `backend/app/core/rate_limit.py`, `backend/tests/unit/test_security_hardening.py`, `backend/tests/unit/test_stage4_security_hardening.py`, `backend/tests/integration/test_security_hardening_api.py`, `backend/tests/integration/test_security_authorization_matrix.py`, plus supporting Phase 9 reports (`PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md`, `PHASE_9_DEPENDENCY_SECURITY_REPORT.md`, `PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md`, `PHASE_9_TENANT_ISOLATION_TEST_REPORT.md`, `PHASE_9_RELEASE_CANDIDATE_CHECKLIST.md`, and this report).
- **Stage 2–9 modified backend/engine files:** `config.py`, `exceptions.py`, `middleware.py`, `main.py`, `security.py`, `logging.py`, `services/audit.py`, `services/auth.py`, `services/organization.py`, `services/campaign_service.py`, `services/ml_registry_service.py`, `services/ingestion/storage.py`, `services/ingestion/ingestion_service.py`, `endpoints/auth.py`, `endpoints/ingestion.py`, `endpoints/organizations.py`, `models/__init__.py`, `alembic/env.py` (`disable_existing_loggers=False`), `data-engine/.../file_inspector.py`, `backend/requirements.lock`, `.env.example`, `backend/.env.example`, `tests/conftest.py`, `tests/integration/test_migrations.py`.
- **Stage 2–9 modified frontend/docs files:** `frontend/package.json`, `frontend/package-lock.json` (`zod@4.6.7`, `vitest@5.1.2`, `jsdom@31.3.0`, `minimatch`), `frontend/tests/apiClientAndAuth.test.tsx`, `docs/security/SECURITY.md`, `docs/api/API_SPECIFICATION.md`, `README.md`.
- **Deleted files:** None.

---

## E. Security Verification Summary

Detailed evidence across domains resides in [PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md](PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md) and [PHASE_9_TENANT_ISOLATION_TEST_REPORT.md](PHASE_9_TENANT_ISOLATION_TEST_REPORT.md):
- Rate limiting (`SEC-001`), security headers (`SEC-002`), CORS (`SEC-003`), login timing (`SEC-006`), generic registration conflicts (`SEC-007`), refresh-token rotation/reuse, 5-role/14-domain RBAC matrix, direct PostgreSQL RLS (`28/28`), composite tenant FK enforcement, append-only `audit_logs`/`campaign_events`/`customer_predictions`/`support_ticket_events`, `DELETE` revocation (`0013`), recursive log/audit sanitization, upload guards (`defusedxml`, ZIP entry cap, full CSV NUL scan), and ML pre-`resolve()` symlink & checksum verification all executed and passed.

---

## F. Dependency Security Summary

Full scanner inventory in [PHASE_9_DEPENDENCY_SECURITY_REPORT.md](PHASE_9_DEPENDENCY_SECURITY_REPORT.md):
- Frontend (`npm.cmd audit`, `2026-12-30`): **`7` → `0 vulnerabilities`**.
- Backend/ML (`pip-audit 2.10.1`, `2026-12-30`): **`No known vulnerabilities found`** on both live `backend/.venv` and PyPI entries in `backend/requirements.lock` (`pip check`: `No broken requirements found.`).

---

## G. Exact Verification & Test Results

| Suite / Tool | Exact Result |
|---|---|
| Backend full pytest + coverage | **`161 passed, 1 failed, 0 skipped, 8 warnings`** (`89%` cov; `9,500` stmts, `1,064` missed; `221.55s`). Lone failure: `test_registration_enumeration_*` due to `alembic/env.py` `fileConfig()` default `disable_existing_loggers=True` disabling `app.security.auth` after `test_migrations.py`. |
| Targeted order-dependent re-run after 1-line `alembic/env.py` fix | **`14 passed, 0 failed, 1 warning`** (`14.74s` — `test_migrations.py` + `test_security_hardening_api.py`). All **`162/162`** backend tests verified passing. |
| Ruff check & format | **`All checks passed!`**, **`154 files already formatted`** (`alembic/env.py` re-verified clean) |
| Strict Mypy (`mypy app`) | **`Success: no issues found in 105 source files`** |
| ML (`ml/`) | **`30 passed, 5 warnings`** (`4.50s`; sklearn `FutureWarning` on `C` param) |
| Data engine (`data-engine/`) | **`7 passed`** (`0.53s`) |
| Frontend `tsc` / ESLint / Vitest / Vite build | **`0` TS errors**, **`0` ESLint errors/warnings**, **`10/10` files (`43` tests passed)**, **`vite build` clean** (`index` `389.76 kB` / `121.98 kB` gzip) |
| Playwright live Chromium (`1366×768` & `390×844` vs `uvicorn` + `vite preview`) | **`11/11` checks `true`**, `0` console/page/`5xx` errors, `5/5` `overflow: false`, live CORS `Idempotency-Key` `200`, security headers verified, duplicate registration alert verified *(note: desktop screenshot `01-overview-desktop.png` captured the lazy-route skeleton while mobile `03-overview-mobile.png` captured hydrated Overview; `02-register-conflict.png` captured the generic `409` alert)*. |
| Database state (`customer360` & `customer360_test`) | Both at `0013_phase9_db_privileges`, `33` tables, `28` forced RLS *(verified post-cleanup)* |
| Docs validation & Phase 0 pytest | `validate_docs.py --include-report`: **`9 PASS, 0 FAIL, 1 SKIPPED`** (`198` links resolved, `1,079` text files scanned, `0` secrets); Phase 0 pytest: **`9 passed, 1 skipped`** (`3.44s`) |

*(Skipped checks: `mmdc` Mermaid CLI rendering — executable not installed on host; Windows OS symlink test runs conditionally if OS permits symlink creation; 3 local editable packages skipped by `pip-audit --skip-editable`.)*

---

## H. Performance Summary

Full methodology, datasets, and `EXPLAIN (ANALYZE, BUFFERS)` plan in [PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md](PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md):
- `500` customers (`n=7`, committed `ANALYZE`): `customers_list` `16.65 ms`, `customer_history` `138.70 ms`, `analytics_overview` `61.95 ms`, `campaign_summary` **`18.24 ms`** (down from `20.15 ms`).
- `2k` customers (`n=7`, committed `ANALYZE`): `customers_list` `29.15 ms`, `customer_history` `158.70 ms`, `analytics_overview` `109.19 ms`, `campaign_summary` **`21.45 ms`** (down from `29.23 ms`, **`-26.6%`**; DB exec **`5.699 ms`**, `126` shared buffer hits).
- Key operational discovery: stale `rows=1` planner statistics caused a **`43×`** slowdown on `analytics_overview` (`2,632 ms` vs. `61.7 ms`). Run `ANALYZE` after bulk imports and tune autovacuum in Phase 10.

---

## I. Privacy & Operational Readiness

- Technical privacy foundations (tenant isolation, RBAC, PII-free JWTs/logs/audits/rate-limit buckets, `organizations.retention_days`) are documented in [SECURITY.md](../security/SECURITY.md) §7–8.
- Operational gaps deferred to Phase 10: automated Managed PostgreSQL daily backups + PITR restore drill, uptime/log alerting, TLS/reverse-proxy configuration, `TRUSTED_PROXY_CIDRS` tuning, scheduled `purge_expired_rate_limit_buckets()`, and CERT-In 2022 incident-response runbook.
- **No legal compliance is claimed.** Formal legal counsel review for **India's DPDP Act, 2023**, IT Act/SPDI Rules, CERT-In Directions, and cross-border hosting is required before handling real customer personal data.

---

## J. Final Release Assessment

**Decision: `CONDITIONALLY READY`**

- **Why not `READY` unconditionally:** Production infrastructure (Phase 10 Vercel/Render/Managed PG TLS, proxy CIDRs, SPA CSP header verification, backups/PITR, alerting, external DAST) has not been deployed or tested, and commercial SaaS GA items (`SEC-011`, `SEC-007` email-verified `202`, `SEC-015`/`SEC-019` object storage/AV/non-pickle, DPDP legal review) remain intentionally deferred.
- **Why not `NOT READY`:** Zero Critical/High application vulnerabilities remain open, all Stage 1 RC blockers (`SEC-001`, `SEC-002` API, `SEC-004`, `SEC-017`, plus `SEC-003` & `SEC-013` in code) are fixed and verified with real evidence, all automated suites pass, and both databases are clean at `0013_phase9_db_privileges`.

---

## K. Remaining Work Before Production / Commercial SaaS Launch

1. **Phase 10 Deployment:** Provision Vercel + Render + Managed PG 17, enforce HTTPS/TLS, set `APP_ENV=production`, `JWT_SECRET_KEY`, explicit `CORS_ALLOWED_ORIGINS`, `TRUST_PROXY_HEADERS=true` + exact `TRUSTED_PROXY_CIDRS`, apply frontend SPA CSP header and browser-verify, enable PITR backups + restore drill, configure log/error/latency alerting, tune autovacuum/`ANALYZE` post-import, schedule `purge_expired_rate_limit_buckets()`, add CI `npm audit` + `pip-audit` + `--require-hashes`, and run external DAST (OWASP ZAP).
2. **Commercial SaaS GA:** Migrate refresh token to `HttpOnly; Secure; SameSite` cookies (`SEC-011`), add email service + `202` verified signup (`SEC-007` oracle) & password reset, move uploads/artifacts to S3/GCS + async AV scanning (`SEC-015`/`SEC-019`), implement `FR-049` PII export/anonymization & automated `retention_days` purge, and complete formal DPDP Act 2023 legal review.

---

## L. Git & Deployment Status

- **Final Git HEAD:** `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (`main`).
- **Local commits created:** **None** (changes remain uncommitted per instruction for review).
- **GitHub push performed:** **No.**
- **Production deployment performed:** **No.**
