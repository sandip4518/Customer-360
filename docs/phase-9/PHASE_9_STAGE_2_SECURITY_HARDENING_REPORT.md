# Phase 9 — Stage 2: Authentication & API Security Hardening Report

> **Status:** **Implementation and verification complete; awaiting engineering review. Stage 2 has not been declared accepted. Phase 9 Stage 3 has not started.**  
> **Baseline Commit:** `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (`main`, Phase 8 final accepted baseline)  
> **Final Git HEAD:** `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (no commit created — uncommitted working-tree changes awaiting review authorization)  
> **GitHub Push:** **None.** Zero commits pushed to any remote.

---

## 1. Executive Summary

Phase 9 Stage 2 hardens Customer 360's authentication surface, HTTP response headers, CORS preflight behavior, and staging/production configuration safety against the six findings assigned from [PHASE_9_STAGE_1_SECURITY_READINESS_AUDIT.md](PHASE_9_STAGE_1_SECURITY_READINESS_AUDIT.md):

- **SEC-001 (Rate Limiting):** Implemented atomic, multi-worker/multi-instance safe **PostgreSQL-backed** fixed-window rate limiting (`rate_limit_buckets`, migration `0012_phase9_rate_limits`) across `/auth/login` (dual per-IP and per-IP+email buckets), `/auth/register`, `/auth/refresh`, `/ingestion/upload`, and `/ingestion/batches/{batch_id}/retry`, with proxy-safe `X-Forwarded-For` handling, HMAC-SHA256 hashed bucket keys (zero plaintext IPs/emails persisted), and HTTP `429 RATE_LIMIT_EXCEEDED` + `Retry-After`.
- **SEC-002 (Security Response Headers):** Implemented pure-ASGI `SecurityHeadersMiddleware` plus unhandled-500 header application in `exceptions.py`, emitting `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, strict API `Content-Security-Policy` (scoped dev/test docs CSP strictly on `/docs`, `/docs/oauth2-redirect`, `/redoc` when enabled), and environment-scoped `Strict-Transport-Security`.
- **SEC-003 (CORS `Idempotency-Key`):** Added `Idempotency-Key` to `allow_headers` and exposed `X-Request-ID` and `Retry-After` in `expose_headers`, while forbidding wildcard `*` origins whenever `CORS_ALLOW_CREDENTIALS=true` (all environments) and validating explicit origins.
- **SEC-006 (Login Timing Hardening):** Added process-initialized Argon2id dummy verification (`verify_dummy_password`) when an account does not exist, narrowing the observed `17.9 ms` vs. `184.6 ms` (`10.3×`) gap to `98.9 ms` vs. `90.3 ms` in matched 6+6 local probes.
- **SEC-007 (Registration Enumeration):** Replaced `EMAIL_ALREADY_EXISTS` and `ORGANIZATION_SLUG_EXISTS` public responses with a single generic `409 REGISTRATION_UNAVAILABLE` payload while preserving internal structured `conflict_reason` logs (no PII/secrets) and full transaction rollback integrity. Honestly documented the remaining `201` vs. `409` status-code oracle inherent to synchronous token-issuing registration prior to email-service integration.
- **SEC-013 (Staging Configuration Hardening):** Hardened `Settings` so `staging` defaults to `OPENAPI_ENABLED=false` (opt-in only; permanently forbidden `true` in `production`), `DEBUG=false`, `HSTS_ENABLED=true`, `RATE_LIMIT_ENABLED=true`, `RATE_LIMIT_BACKEND="postgres"`, and explicit non-wildcard `CORS_ALLOWED_ORIGINS`.

---

## 2. Exact Baseline & Final Git State

| Item | Value |
|---|---|
| Repository | `D:\Customer 360` |
| Branch | `main` |
| Baseline HEAD | `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` |
| Final HEAD | `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (unchanged; no commit created) |
| Alembic Head (pre-Stage 2) | `0011_phase8_campaigns` (`32` tables, `28` forced RLS) |
| Alembic Head (post-Stage 2) | `0012_phase9_rate_limits` (`33` tables, `28` forced RLS) on both `customer360` and `customer360_test` |
| New Dependencies Installed | **None** |
| GitHub Push Performed | **No** |

---

## 3. Findings Addressed

| Finding ID | Stage 1 Severity | Status After Stage 2 | Notes |
|---|---|---|---|
| **SEC-001** | High (RC Blocker) | **Remediated** | PostgreSQL atomic fixed-window rate limiter on login, register, refresh, upload, and batch retry; no password-reset/recovery endpoints exist in the codebase. |
| **SEC-002** | High (RC Blocker) | **Remediated (API)** | Present on `2xx`, `4xx`, unhandled `500`, and `OPTIONS` preflight responses; frontend Vercel/reverse-proxy CSP baseline documented (§7). |
| **SEC-003** | Medium (Conditional RC Blocker) | **Remediated** | `Idempotency-Key` allowed; `Retry-After` and `X-Request-ID` exposed; wildcard+credentials forbidden; explicit origin validation enforced. |
| **SEC-006** | Medium | **Mitigated** | Dummy Argon2id check executed on unknown accounts; observed averages converged (`98.9 ms` vs. `90.3 ms`). Cryptographic constant-time execution is **not** claimed. |
| **SEC-007** | Medium | **Partially Remediated (Message/Code)** | Public error code/message enumeration eliminated (`REGISTRATION_UNAVAILABLE`). `201` vs. `409` status oracle remains until an email-verification `202` flow exists (§9). |
| **SEC-013** | Medium (Conditional RC Blocker) | **Hardened in Code** | Local `Settings` prevents unsafe staging defaults and misconfigurations; actual deployed Render/Vercel staging config remains deployment-dependent (§10). |

---

## 4. Files Created, Modified, and Deleted

### Created
- [0012_phase9_rate_limits.py](../../backend/alembic/versions/0012_phase9_rate_limits.py) — Additive, reversible migration creating global pre-auth `rate_limit_buckets` and granting least-privilege DML to `customer360_app`.
- [rate_limit.py](../../backend/app/models/rate_limit.py) — SQLAlchemy 2.x `RateLimitBucket` ORM model.
- [rate_limit.py](../../backend/app/core/rate_limit.py) — `RateLimiter` protocol, `PostgresRateLimiter`, `InMemoryRateLimiter`, HMAC-SHA256 key builder, proxy-safe `resolve_client_ip`, `purge_expired_rate_limit_buckets`, and `enforce_rate_limit`.
- [test_security_hardening.py](../../backend/tests/unit/test_security_hardening.py) — `9` unit tests covering rate limiting, proxy spoofing, headers (`200`/`404`/`422`/`500`/`OPTIONS`/`/docs`), HSTS, CORS, staging config validation, and dummy Argon2id verification.
- [test_security_hardening_api.py](../../backend/tests/integration/test_security_hardening_api.py) — `5` PostgreSQL integration tests covering atomic concurrency, expiry/purge, zero PII in buckets, endpoint `429`+`Retry-After`, registration non-enumeration + safe logging, and login timing observation.
- [PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md](PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md) — This report.

### Modified
- [config.py](../../backend/app/core/config.py) — Typed rate-limit, proxy-trust, HSTS, CSP, CORS credential/origin validation, and `OPENAPI_ENABLED` settings + fail-safe environment validators.
- [exceptions.py](../../backend/app/core/exceptions.py) — Added `headers` support on `AppError`/`build_error_response`, added `RateLimitExceededError` (`429` + `Retry-After`), and invoked `apply_security_headers` on unhandled `500` responses returned via Starlette's outer `ServerErrorMiddleware`.
- [middleware.py](../../backend/app/core/middleware.py) — Added pure-ASGI `SecurityHeadersMiddleware`, `apply_security_headers`, `DOCS_UI_PATHS`, and `DOCS_UI_CSP`.
- [main.py](../../backend/app/main.py) — Wired `app.state.settings`, `app.state.rate_limiter`, `SecurityHeadersMiddleware` (outermost), `Idempotency-Key` in `allow_headers`, and `X-Request-ID`/`Retry-After` in `expose_headers`.
- [security.py](../../backend/app/core/security.py) — Added process-initialized `_DUMMY_PASSWORD_HASH` and `verify_dummy_password`.
- [auth.py](../../backend/app/services/auth.py) — Called `verify_dummy_password` on nonexistent users in `login_user`; replaced `EMAIL_ALREADY_EXISTS`/`ORGANIZATION_SLUG_EXISTS` with generic `REGISTRATION_UNAVAILABLE` + safe internal `conflict_reason` logging.
- [auth.py](../../backend/app/api/v1/endpoints/auth.py) — Wired `enforce_rate_limit` on `/register`, `/login` (dual IP + IP+email), and `/refresh`.
- [ingestion.py](../../backend/app/api/v1/endpoints/ingestion.py) — Wired `enforce_rate_limit` on `/upload` (before buffering file bytes) and `/batches/{batch_id}/retry`.
- [__init__.py](../../backend/app/models/__init__.py) — Registered `RateLimitBucket`.
- [conftest.py](../../backend/tests/conftest.py) — Set `RATE_LIMIT_BACKEND="memory"` for DB-free `unit_settings`; added `rate_limit_buckets` to `live_api_client` `TRUNCATE` list.
- [test_migrations.py](../../backend/tests/integration/test_migrations.py) — Updated head/table assertions for `0012_phase9_rate_limits` (keeping `EXPECTED_RLS_TABLES` at 28) and added explicit `0011 -> 0012 -> 0011 -> 0012` round-trip test.
- [apiClientAndAuth.test.tsx](../../frontend/tests/apiClientAndAuth.test.tsx) — Added `RegisterPage` test verifying display of generic `REGISTRATION_UNAVAILABLE` message without exposing account existence.
- [.env.example](../../.env.example) and [backend/.env.example](../../backend/.env.example) — Documented new environment variables (zero secrets).

### Deleted
- **None.**

---

## 5. Implementation Decisions & Rationale

- **PostgreSQL over in-memory/Redis:** Repository inspection confirmed no Dockerfile, Gunicorn config, or `render.yaml` yet, while `NFR-004` and `PRD.md` target stateless FastAPI instances on Render backed by Managed PostgreSQL (Phase 10), and `docker-compose.yml` intentionally contains PostgreSQL 17 only (no Redis). Using PostgreSQL provides multi-worker and multi-instance shared rate-limit state with zero new infrastructure.
- **Pure-ASGI `SecurityHeadersMiddleware` + unhandled-500 handler hook:** Testing exposed a real Starlette execution-order nuance: `ServerErrorMiddleware` intercepts unhandled `Exception`s **outside** user `add_middleware()` layers. Calling `apply_security_headers()` inside `handle_unexpected_error()` guarantees unhandled `500` JSON envelopes receive identical security headers without adding broad exception-swallowing middleware.
- **Zero password/IP/email persistence:** `rate_limit_buckets.bucket_key` stores HMAC-SHA256 digests keyed by `JWT_SECRET_KEY` (SHA-256 fallback only in secretless local unit tests), preventing offline rainbow-table reversal of IPv4 addresses or emails from a database dump.
- **Fail-closed on DB errors:** If PostgreSQL fails during a rate-limit check, `PostgresRateLimiter` logs only `policy_name` + `error_type` and raises `DatabaseUnavailableError` (`503`), preventing outages from silently disabling brute-force controls.

---

## 6. Rate-Limiting Architecture & Deployment Limitations (SEC-001)

### Storage & Concurrency
- **Table:** `rate_limit_buckets` (`bucket_key VARCHAR(64) PK`, `policy_name VARCHAR(64)`, `window_start TIMESTAMPTZ`, `expires_at TIMESTAMPTZ`, `hit_count INTEGER CHECK >= 1`, index `idx_rate_limit_buckets_expires_at`).
- **Atomicity:** Single SQL `INSERT ... ON CONFLICT (bucket_key) DO UPDATE ... RETURNING hit_count, expires_at` row-locked by PostgreSQL. Concurrent bursts cannot bypass limits (verified live: 10 threads racing for `limit=3` → exactly `3` allowed, `7` rejected).
- **Transaction Independence:** Increments commit in their own short session (`session_factory()`) so failed logins (`401`), conflicts (`409`), and oversized uploads (`413`) remain counted.
- **Window Rollover & Housekeeping:** Expired rows are reused in place on conflict; `purge_expired_rate_limit_buckets(session)` is provided for periodic cleanup.

### Endpoint Policies (Configurable via `Settings`)

| Endpoint | Policy Key(s) | Default Limit / Window | Identity Scope |
|---|---|---|---|
| `POST /api/v1/auth/login` | `auth_login_ip`, `auth_login_ip_email` | `20 / 60s` (IP), `5 / 60s` (IP+email) | Proxy-safe client IP; normalized email + IP (avoids trivial cross-IP victim lockout) |
| `POST /api/v1/auth/register` | `auth_register_ip` | `10 / 300s` | Proxy-safe client IP |
| `POST /api/v1/auth/refresh` | `auth_refresh_ip` | `30 / 60s` | Proxy-safe client IP |
| `POST /api/v1/ingestion/upload` | `ingestion_upload` | `20 / 300s` | Verified JWT `(organization_id, user_id)` — enforced before reading upload bytes |
| `POST /api/v1/ingestion/batches/{id}/retry` | `ingestion_retry` | `20 / 300s` | Verified JWT `(organization_id, user_id)` |
| Password reset / recovery | *Not implemented* | N/A | Inspected all `backend/app/api/v1/endpoints/*.py`; no reset/recovery routes exist yet |
| `POST /api/v1/invitations/accept` & `/reject` | *Inspected; deferred* | N/A | Protected by 256-bit CSPRNG invitation tokens rather than user-chosen passwords |

### Proxy Trust & Spoofing Prevention
- `TRUST_PROXY_HEADERS` defaults to `false`; `X-Forwarded-For` is ignored unless both `TRUST_PROXY_HEADERS=true` and `request.client.host` matches `TRUSTED_PROXY_CIDRS`.
- When trusted, `X-Forwarded-For` is scanned **right-to-left**, skipping trusted proxy hops and stopping on the first untrusted valid IP literal (or failing back to the direct peer on malformed entries).

### Limitations
- **In-memory backend (`RATE_LIMIT_BACKEND=memory`):** Process-local only; permitted solely in `development`/`test` and rejected at startup in `staging`/`production`. Not suitable for multi-worker or multi-instance production.
- **Distributed credential stuffing:** Because account throttling is keyed by `(IP, email)`, a distributed botnet rotating IPs is bounded primarily by per-IP limits; adding edge/WAF limits (Render/Cloudflare) and optional global per-account cooldown/CAPTCHA is recommended prior to commercial SaaS launch.
- **Fixed-window boundary burst:** Fixed windows allow up to 2× burst across a window edge (acceptable baseline; sliding-window/token-bucket can be considered later if abuse warrants).
- **Cleanup scheduling:** No background cron exists yet to run `purge_expired_rate_limit_buckets()` automatically.
- **Extra DB round-trip:** Auth/upload endpoints incur one lightweight indexed PK upsert per request (`~7–9 ms` total on local Docker PG 17 for rejected `429` login probes).

---

## 7. Security-Header & CSP Configuration (SEC-002)

| Header | Backend API / Health / Errors / `OPTIONS` | OpenAPI UI (`/docs`, `/redoc`) — non-prod only |
|---|---|---|
| `X-Content-Type-Options` | `nosniff` | `nosniff` |
| `X-Frame-Options` | `DENY` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | `strict-origin-when-cross-origin` |
| `Content-Security-Policy` | `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` | `default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; font-src 'self' https://fonts.gstatic.com; frame-ancestors 'none'; base-uri 'self'` |
| `Strict-Transport-Security` | **Absent** in `development`/`test`; **`max-age=31536000; includeSubDomains`** by default in `staging`/`production` (overridable via `HSTS_ENABLED`, no `preload` flag emitted automatically) | Same as API |

### Documented CSP Exceptions & Frontend Deployment Note
- **Docs-only exception:** `'unsafe-inline'` and `cdn.jsdelivr.net` / `fonts.googleapis.com` / `fonts.gstatic.com` / `fastapi.tiangolo.com` are emitted **exclusively** on `DOCS_UI_PATHS` when `openapi_enabled` is `True` (development/test, or explicit opt-in staging) because FastAPI's bundled Swagger UI / ReDoc HTML requires inline bootstrap scripts and CDN assets. **Never** emitted on API JSON responses or in `production`.
- **Frontend SPA CSP (Phase 10 Vercel/proxy deployment):** FastAPI does not serve the React SPA. Code inspection of `frontend/src` and `frontend/index.html` confirmed zero external `https://` URLs, zero `dangerouslySetInnerHTML`, zero `eval(`, a `data:image/svg+xml` favicon, and **4 inline `style={{...}}` usages** across React TSX files. Recommended starting header for browser-verified Phase 10 deployment (not injected blindly into `index.html` without live browser testing):  
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://<backend-api-origin>; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`  
  *(If the 4 inline `style={{...}}` attributes are converted to CSS classes, `'unsafe-inline'` can be removed from `style-src`.)*

---

## 8. CORS Behavior & Preflight Evidence (SEC-003)

- `allow_origins`: `settings.CORS_ALLOWED_ORIGINS` (validated `http://` or `https://` origins without path/query/fragment; empty list forbidden in `staging`/`production`).
- `allow_credentials`: `settings.CORS_ALLOW_CREDENTIALS` (default `True`); wildcard `"*"` is **rejected in every environment** when credentials are enabled, and unconditionally rejected in `staging`/`production`.
- `allow_methods`: `["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]`.
- `allow_headers`: `["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"]`.
- `expose_headers`: `["X-Request-ID", "Retry-After"]` (enables cross-origin React clients to read rate-limit backoff and correlation IDs).
- **Verified preflight (`OPTIONS /api/v1/ingestion/upload`):**
  - Allowed origin `http://localhost:5173` + `Authorization,Idempotency-Key` → **`200 OK`**, `Access-Control-Allow-Origin: http://localhost:5173`, `Access-Control-Allow-Headers: Accept, Accept-Language, Authorization, Content-Language, Content-Type, Idempotency-Key, X-Request-ID`.
  - Disallowed origin `https://attacker.example.com` + `Authorization,Idempotency-Key` → **`400 Bad Request`**, `Access-Control-Allow-Origin: None`.

---

## 9. Authentication & Registration Behavior Changes (SEC-006, SEC-007)

### Login Timing Mitigation (SEC-006)
- `app/core/security.py` generates `_DUMMY_PASSWORD_HASH` once per process using the exact same `PasswordHasher()` Argon2id parameters (`memory=65536 KiB, time_cost=3, parallelism=4`) without committing a static hash literal.
- `login_user()` calls `verify_dummy_password(payload.password)` when `user is None`, records `auth.login_failed`, commits, and raises the identical `401 INVALID_CREDENTIALS` (`"Invalid email or password."`).
- **Important caveat:** Observed latency convergence is empirical evidence that both paths exercise Argon2id; it is **not** a guarantee of cryptographic constant-time execution (DB lookup latency, cold paths, and OS scheduling jitter remain).

### Registration Non-Enumeration (SEC-007)
- Duplicate email and duplicate organization slug both roll back atomically (zero orphan users or organizations) and return the identical public response:
  - HTTP `409 Conflict`
  - `code`: `REGISTRATION_UNAVAILABLE`
  - `message`: `"Unable to complete registration with the provided details. Try signing in or using a different workspace slug."`
- Internal structured logs emit `logger.info("Registration conflict rejected", extra={"conflict_reason": ...})` (`email_conflict` | `organization_slug_conflict` | `integrity_conflict`) with zero emails, passwords, user IDs, or organization names.
- Frontend `RegisterPage.tsx` already surfaces safe envelope messages via `extractSafeErrorMessage`; added a Vitest test confirming clean rendering of `REGISTRATION_UNAVAILABLE` without `"already exists"`.
- **Remaining UX / verification-flow implication:** Because Customer 360 has no outbound email-delivery service yet, synchronous registration still returns `201 Created` (with tokens) for valid new signups and `409 Conflict` for duplicates. **A `201` vs. `409` status-code oracle therefore remains** until an email-verification `202 Accepted` flow is added prior to commercial SaaS GA (mitigated operationally today by `SEC-001` registration rate limiting).

---

## 10. Environment-Specific Staging & Production Configuration (SEC-013)

| Setting | `development` / `test` | `staging` | `production` |
|---|---|---|---|
| `DEBUG` | Allowed | **Forbidden `true`** | **Forbidden `true`** |
| `OPENAPI_ENABLED` | Default `true` | **Default `false`** (explicit opt-in allowed) | **Always `false`** (`true` rejected at startup) |
| `CORS_ALLOWED_ORIGINS` | Explicit origins (`*` rejected if credentials enabled) | **Explicit non-empty origins; `*` forbidden** | **Explicit non-empty origins; `*` forbidden** |
| `HSTS_ENABLED` | Default `false` | **Default `true`** (overridable to `false` for private HTTP staging) | **Default `true`** |
| `RATE_LIMIT_ENABLED` | Default `true` (overridable) | **Must be `true`** | **Must be `true`** |
| `RATE_LIMIT_BACKEND` | Default `postgres` (`memory` allowed for local/unit tests) | **Must be `postgres`** | **Must be `postgres`** |
| `JWT_SECRET_KEY` | Optional if auth unused (`>=32` chars if set) | **Required `>=32` chars** | **Required `>=32` chars** |
| `EXPOSE_INVITATION_TOKEN_FOR_DEV` | Allowed | **Forbidden `true`** | **Forbidden `true`** |

**Deployment-dependent caveat:** Local `Settings` validation prevents unsafe defaults and misconfigurations at startup. Actual Render/Vercel staging environment variables, TLS termination, reverse-proxy `X-Forwarded-For` hops (`TRUSTED_PROXY_CIDRS`), and network exposure controls remain unverified until staging infrastructure is provisioned in Phase 10.

---

## 11. Tests & Static Checks Executed (Exact Results)

| Suite / Check | Exact Result |
|---|---|
| Backend unit (`pytest -m unit -q`) | **`72 passed, 84 deselected, 1 warning`** (`7.04s`) |
| Full backend regression (`pytest --cov=app --cov-report=term-missing -ra`) | **`154 passed, 2 failed, 0 skipped, 8 warnings`** (`89%` coverage; `9,451` stmts, `1,055` missed; `254.29s`). Zero pre-existing regressions; both failures were test-setup defects in new `test_security_hardening_api.py` (`system_key` hyphen vs. underscore, and `caplog` cleared by `configure_logging()`). |
| Targeted re-run after fixing those 2 test-setup lines (zero prod code edits) | **`5 passed, 0 failed, 1 warning`** (`4.27s`) — `test_security_hardening_api.py` (`100%`). All `156` backend tests accounted for and passing across the code state. |
| ML package (`pytest -q`) | **`30 passed, 5 warnings`** (`9.25s`) |
| Data engine (`pytest -q`) | **`7 passed`** (`1.68s`) |
| Phase 0 foundation (`pytest tests/test_phase0_foundation.py -q`) | **`9 passed, 1 skipped`** (`10.22s`) |
| Ruff check (`ruff check app tests alembic`) | **`All checks passed!`** (`exit 0`) |
| Ruff format (`ruff format --check app tests alembic`) | **`151 files already formatted`** (`exit 0`) |
| Strict Mypy (`mypy app`) | **`Success: no issues found in 105 source files`** (`exit 0`) |
| Frontend TypeScript (`tsc -p tsconfig.app.json --noEmit`) | **`0 errors`** (`exit 0`) |
| Frontend ESLint (`npm.cmd run lint`) | **`0 errors, 0 warnings`** (`exit 0`) |
| Frontend Vitest (`npm.cmd run test`) | **`10 files passed, 43 tests passed`** (`14.24s`; includes new `RegisterPage` generic conflict test) |
| Frontend Build (`npm.cmd run build` — `tsc -b && vite build`) | **Built cleanly** (`5.52s`; initial entry chunk `389.76 kB` / `121.98 kB` gzip) |

**Key Stage 2 backend module coverage (from full run):** `middleware.py` **`100%`**, `exceptions.py` **`100%`**, `models/rate_limit.py` **`100%`**, `main.py` **`98%`**, `endpoints/auth.py` **`97%`**, `security.py` **`93%`**, `rate_limit.py` **`92%`**, `config.py` **`92%`**, `services/auth.py` **`88%`**, `endpoints/ingestion.py` **`86%`**.

---

## 12. Comparable Before / After Live Security Probes (`customer360_test`)

Executed via scratch script against PostgreSQL 17 (`customer360_test`) and cleaned up immediately afterward (`CLEANUP_COMPLETE`):

| Probe | Stage 1 Baseline (`2a21c37`) | Stage 2 Hardened Working Tree |
|---|---|---|
| **SEC-001:** 12× rapid invalid `/auth/login` (same email) | `[401]*12`, no `Retry-After` | `[401, 401, 401, 401, 401, 429, 429, 429, 429, 429, 429, 429]`, `Retry-After: 60` |
| **SEC-002:** `/health/live` security headers | All 5 headers `None` | `nosniff`, `DENY`, `strict-origin-when-cross-origin`, `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`; HSTS `None` in local HTTP test env |
| **SEC-003:** `OPTIONS /api/v1/ingestion/upload` (`Idempotency-Key`) | `400 Bad Request` (`Idempotency-Key` absent) | `200 OK`; `Allow-Headers` includes `Idempotency-Key`; `Expose-Headers` includes `X-Request-ID`, `Retry-After` |
| **SEC-006:** 6 unknown vs. 6 existing login latency | `17.9 ms` avg vs. `184.6 ms` avg (`10.3×` gap) | `98.9 ms` avg (`[133.9, 87.9, 88.9, 87.6, 99.1, 95.7]`) vs. `90.3 ms` avg (`[98.5, 89.2, 88.5, 92.1, 87.0, 86.6]`) |
| **SEC-007:** Duplicate email on `/auth/register` | `409 EMAIL_ALREADY_EXISTS` | `409 REGISTRATION_UNAVAILABLE` (`"Unable to complete registration with the provided details. Try signing in or using a different workspace slug."`) |
| **SEC-013:** `APP_ENV="staging"` with `*` CORS / defaults | Wildcard `True`, OpenAPI `True` | Wildcard **`False`**, OpenAPI default **`False`**, HSTS default **`True`** |

---

## 13. Remaining Limitations & Unresolved Findings

- **Out of scope for Stage 2 (deferred to later Phase 9 stages):** `SEC-004` (`zod` runtime advisory), `SEC-005` (dev-only npm advisories), `SEC-017` (`pip-audit` Python CVE scan gate), `SEC-008` (list recursion in sanitizers), `SEC-009` (audit-log pagination/filters), `SEC-010` (XLSX ZIP entry cap), `SEC-011` (`HttpOnly` refresh cookie), `SEC-012` (access JWT `jti` denylist / member-removal refresh revocation), `SEC-014` (`DELETE` grant tightening), `SEC-015`/`SEC-019` (malware scanning, object storage, pickle trust boundary), `SEC-016` (doc drift), `SEC-018` (CSV NUL scan past 64 KiB), `SEC-020` (double CTE in campaign summary).
- **Stage 2 residual caveats:** `201` vs. `409` status oracle on `/auth/register` pending email verification (`SEC-007`); non-cryptographic timing residual (`SEC-006`); fixed-window boundary burst and unscheduled cleanup of expired `rate_limit_buckets` (`SEC-001`); deployed staging environment verification pending Phase 10 (`SEC-013`); frontend SPA CSP header not yet browser-verified against a production reverse proxy (`SEC-002`).

---

## 14. Migration Status

- **Migration added:** `0012_phase9_rate_limits` (revises `0011_phase8_campaigns`).
- **Justification:** Shared multi-worker / multi-instance PostgreSQL rate-limiting state (`rate_limit_buckets`) without adding Redis or external services.
- **RLS design:** Global pre-auth table (`relrowsecurity=false`), matching `users`, `roles`, `refresh_tokens`, and `alembic_version`. Tenant-owned table RLS count remains **`28/28` forced RLS**.
- **Reversibility verified:** Both `test_fresh_disposable_db_upgrade_downgrade_reupgrade` and `test_migration_0012_roundtrip_preserves_stage5_campaigns` (`0011 -> 0012 -> 0011 -> 0012`) **passed**, preserving Stage 5 `campaigns` data intact.
- **Final DB state:**
  - `customer360`: `rev=0012_phase9_rate_limits`, `tables=33`, `forced_rls=28`, `nonzero={'alembic_version': 1, 'roles': 5}`
  - `customer360_test`: `rev=0012_phase9_rate_limits`, `tables=33`, `forced_rls=28`, `nonzero={'alembic_version': 1, 'roles': 5}`

---

## 15. Working-Tree & Commit Status

- **Commit status:** **No commit created** (per explicit Stage 2 instruction awaiting authorization). HEAD remains `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78`.
- **Pre-existing unstaged file preserved:** `frontend/tsconfig.app.tsbuildinfo` was already modified prior to Stage 2 and was not intentionally edited or staged. *(Note: `npm.cmd run build` invoked `tsc -b && vite build` during build verification; review `git status` before committing.)*
- **All modified/created Stage 2 files** are listed in §4 and remain unstaged/untracked alongside `docs/phase-9/PHASE_9_STAGE_1_SECURITY_READINESS_AUDIT.md`.

---

## 16. GitHub Push Confirmation

**No `git push` command was executed.** All work remains strictly local on branch `main`.

> **Stage 2 complete — awaiting engineering review and authorization before committing or beginning Phase 9 Stage 3.**
