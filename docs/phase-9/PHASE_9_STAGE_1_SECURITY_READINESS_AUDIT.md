# Phase 9 — Stage 1: Security & Production Readiness Audit

> **Status:** **Phase 9 Stage 1 security and production-readiness audit is complete; awaiting engineering review. Stage 1 has not been declared accepted.**  
> **Audit Mode:** Strictly read-only / audit-only. Zero application code, schema, migration, RBAC, or dependency changes were made.

---

## 1. Executive Summary

Customer 360 (`2a21c37`) demonstrates a strong foundational security posture across multi-tenancy, database enforcement, and application-layer authorization:
- **Zero Critical confirmed application vulnerabilities** were identified in authentication, RBAC, tenant isolation, RLS, SQL injection protection, or audit-log immutability.
- **28/28 tenant-owned tables** enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` under the restricted non-superuser, non-`BYPASSRLS` runtime role `customer360_app` (`rolsuper=false, rolbypassrls=false`).
- **`68` fine-grained permissions** show **`0` drift** between `backend/app/core/permissions.py` and PostgreSQL `roles.permissions_json`.
- **Append-only enforcement** on `audit_logs`, `customer_predictions`, `support_ticket_events`, and `campaign_events` is enforced via PostgreSQL `GRANT SELECT, INSERT` only (`InsufficientPrivilege` verified live on `UPDATE` and `DELETE` on `audit_logs`).
- **Finding Totals (20 unique IDs: `SEC-001`–`SEC-020`):**
  - **Critical:** `0` confirmed application vulnerabilities *(2 dev-only vulnerable packages — `tinypool`, `vitest` — tracked under `SEC-005`)*
  - **High:** `4` total (`3` confirmed: `SEC-001`, `SEC-002`, `SEC-004`; `1` **unverified verification gap**: `SEC-017` — *not* a confirmed vulnerability)
  - **Medium:** `10` confirmed (`SEC-003`, `SEC-005`, `SEC-006`, `SEC-007`, `SEC-008`, `SEC-010`, `SEC-011`, `SEC-013`, `SEC-019`, `SEC-020`)
  - **Low:** `4` confirmed (`SEC-009`, `SEC-012`, `SEC-014`, `SEC-018`)
  - **Informational:** `2` confirmed (`SEC-015`, `SEC-016`)
  - **Confirmed vs. Unverified:** `19` confirmed (`3` High, `10` Medium, `4` Low, `2` Informational) · `1` unverified (`SEC-017`, Python CVE scan not executed because `pip-audit` is not installed).
- **Release-Candidate Blockers:**
  - **Unconditional (`4`):** `SEC-001`, `SEC-002`, `SEC-004` (confirmed), plus `SEC-017` (unverified CVE scan gate — must run before RC, not a confirmed defect).
  - **Conditional (`2`):** `SEC-003` (blocks RC when frontend and backend run on separate origins and send `Idempotency-Key`), `SEC-013` (blocks RC when `APP_ENV=staging` is reachable over the internet or by untrusted clients).

---

## 2. Baseline Git State

| Item | Observed Value |
|---|---|
| Repository | `D:\Customer 360` |
| Branch | `main` |
| HEAD Commit | `2a21c376e3591f04e93b4e3f42c7bda9ffdf0a78` (`2a21c37`) |
| Working Tree (pre-audit) | `M frontend/tsconfig.app.tsbuildinfo` (preserved untouched & unstaged) |
| Alembic Head (`customer360` & `customer360_test`) | `0011_phase8_campaigns` (`32` tables, `28` forced RLS) |
| OpenAPI Surface | `116` paths, `137` HTTP operations (`2` health probes + `135` `/api/v1` operations) |

---

## 3. Authentication & Session Security Findings

### Verified Controls (Working as Designed)
- **Argon2id hashing:** `PasswordHasher()` defaults (`memory=65536 KiB`, `time_cost=3`, `parallelism=4`) with automatic `password_needs_rehash` upgrade (`backend/app/core/security.py:19-59`).
- **JWT validation:** Explicit algorithm allowlist (`HS256`/`HS384`/`HS512`), `require=["sub","type","jti","iss","aud","iat","exp"]`, issuer/audience/type verification, zero PII/password claims (`security.py:86-165`).
- **Production config guardrails:** `DEBUG=false`, wildcard CORS `*` rejected, `JWT_SECRET_KEY >= 32` chars required, `EXPOSE_INVITATION_TOKEN_FOR_DEV=false` enforced when `APP_ENV="production"` (`backend/app/core/config.py:157-177`).
- **Refresh-token security:** 256-bit CSPRNG opaque tokens stored as SHA-256 hashes; row-locked (`SELECT ... FOR UPDATE`) rotation; **reuse detection verified live** (`401 REFRESH_TOKEN_REUSED` revokes entire `token_family_id`).
- **Access token storage:** Frontend holds `access_token` strictly in JS memory (`frontend/src/lib/api/client.ts:39-48`).
- **Membership re-validation:** `authorization.py` re-queries `organization_memberships (status='active')` and `user_roles` on every request (`backend/app/services/authorization.py:49-78`).

### Findings

- **SEC-001 (High — Confirmed, RC Blocker): No rate limiting on authentication or upload endpoints**
  - **Component:** `backend/app/main.py`, `backend/app/api/v1/endpoints/auth.py`, `backend/app/api/v1/endpoints/ingestion.py`
  - **Evidence:** Live burst of 12 consecutive invalid `POST /api/v1/auth/login` requests returned `[401]*12` with zero `429 Too Many Requests` or backoff. No rate-limiting middleware or dependency exists in `backend/app/`.
  - **Verification:** Reproducible via burst `POST /api/v1/auth/login` probe (executed against `TestClient` on `customer360_test`).
  - **Impact:** Brute-force password guessing, credential stuffing, Argon2id CPU exhaustion DoS, and excessive file upload processing.
  - **Remediation:** Add configurable rate limiting (per-IP + per-email on `/auth/login`, `/auth/register`, `/auth/refresh`; per-org/user on `/ingestion/upload`), or enforce at reverse proxy / API gateway plus app-layer safeguard before RC.
  - **RC Blocker:** **YES.**

- **SEC-006 (Medium — Confirmed, Non-blocker; recommended before RC): Login timing side-channel enables email enumeration**
  - **Component:** `backend/app/services/auth.py:189-191`
  - **Evidence:** When `user is None`, `verify_password()` is skipped completely. Live measurement:
    - Unknown emails (6 probes): `[21.9, 17.1, 17.2, 16.7, 18.0, 16.5] ms` (**avg `17.9 ms`**)
    - Existing email wrong password (6 probes): `[172.4, 158.6, 152.1, 317.2, 152.6, 154.8] ms` (**avg `184.6 ms`** — **10.3× slower**)
  - **Verification:** Reproducible via paired `POST /api/v1/auth/login` latency probes comparing unknown vs. registered emails.
  - **Impact:** Remote attackers can distinguish registered vs. unregistered emails via latency despite identical `401 Invalid email or password` responses.
  - **Remediation:** Verify against a precomputed dummy Argon2id hash when `user is None`.
  - **RC Blocker:** No (recommended before RC).

- **SEC-007 (Medium — Confirmed, Non-blocker; SaaS GA): Registration discloses existing account emails**
  - **Component:** `backend/app/services/auth.py:155-169`
  - **Evidence:** Live duplicate registration returned `409 Conflict` with error code `EMAIL_ALREADY_EXISTS`.
  - **Verification:** Submit `POST /api/v1/auth/register` twice with the same email and distinct `organization_slug`.
  - **Impact:** Allows automated account enumeration on public signup.
  - **Remediation:** Evaluate generic signup response / email-verification flow prior to commercial SaaS launch (acceptable trade-off for internal/portfolio demo if documented).
  - **RC Blocker:** No (SaaS GA).

- **SEC-011 (Medium — Confirmed, Non-blocker; SaaS GA): `refresh_token` stored in `sessionStorage` instead of `HttpOnly; Secure` cookie**
  - **Component:** `frontend/src/lib/api/client.ts:39-55`
  - **Evidence:** `window.sessionStorage.setItem('c360.refresh_token', refreshToken)`.
  - **Verification:** Static inspection of `client.ts:39-55`.
  - **Impact:** Documented trade-off: if an XSS vulnerability occurred, an attacker could exfiltrate the refresh token within the open tab.
  - **Remediation:** Migrate refresh token transport to `HttpOnly; Secure; SameSite=Lax/Strict` cookies before commercial multi-tenant launch.
  - **RC Blocker:** No (SaaS GA).

- **SEC-012 (Low — Confirmed, Non-blocker): Stateless access JWT remains valid up to 15 min after logout; membership revocation strips org context rather than revoking refresh family**
  - **Component:** `backend/app/services/auth.py:356-360, 417-449`
  - **Evidence:** Access tokens are not checked against a `jti` denylist; `rotate_refresh_token` sets `active_org_id = None` if membership is inactive rather than revoking the token family. *(Note: `get_active_org_principal` still immediately blocks org-scoped API calls on member removal.)*
  - **Verification:** Static inspection of `auth.py:356-360, 417-449` and `authorization.py:49-78`.
  - **Impact:** After logout, an already-copied access token remains usable for non-revoked endpoints until its 15-min `exp`.
  - **Remediation:** Acceptable for short 15-min TTL; optionally revoke org-bound refresh tokens inside `remove_member` and shorten TTL if high-sensitivity compliance requires it.
  - **RC Blocker:** No.

- **SEC-013 (Medium — Confirmed, Conditional RC Blocker): `staging` environment allows wildcard CORS `*` and enables OpenAPI docs**
  - **Component:** `backend/app/core/config.py:159-166, 194-196`
  - **Evidence:** Live `Settings(APP_ENV="staging", CORS_ALLOWED_ORIGINS=["*"])` evaluated `STAGING_OPENAPI_ENABLED: True`, `STAGING_WILDCARD_CORS_ALLOWED: True`.
  - **Verification:** Instantiate `Settings` with `APP_ENV="staging"` and `CORS_ALLOWED_ORIGINS=["*"]`.
  - **Impact:** Misconfigured staging deployment could expose `/docs`/`/openapi.json` and allow wildcard CORS origins.
  - **Remediation:** Extend wildcard CORS ban to `staging` and make `openapi_enabled` opt-in for `staging` (default `False`).
  - **RC Blocker:** **Conditional** — blocks RC **if `APP_ENV=staging` is internet-facing or reachable by untrusted clients**; non-blocker if staging is strictly private/disabled or not deployed.

---

## 4. RBAC Permission Matrix (`68` Permissions, `5` Roles)

Verified exact match (`ROLE_PERM_DRIFT: {}`) between `backend/app/core/permissions.py` and PostgreSQL `roles.permissions_json`:

| Domain / Permission Group | Total Perms | `OWNER` (68) | `ADMIN` (67) | `ANALYST` (24) | `SUPPORT_AGENT` (23) | `VIEWER` (12) |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| Org / Members / Roles / Audit | 9 | All 9 | 8 (no `org:transfer_ownership`) | `org:read`, `roles:read` | `org:read`, `roles:read` | `org:read` |
| Analytics & Support Foundation | 2 | Both | Both | `analytics:read` | `support:read` | — |
| Source Systems & Ingestion | 9 | All 9 | All 9 | `source_systems:read`, `ingestion:read`, `ingestion:errors:read` | — | `source_systems:read`, `ingestion:read` |
| Customers / Reviews / Merges | 9 | All 9 | All 9 | `customers:read/search`, `identity_reviews:read` | `customers:read/search`, `identity_reviews:read` | `customers:read/search` |
| ML Registry / Inference / Monitoring | 4 | All 4 | All 4 | `ml:read/train/predict` | — | `ml:read` |
| Segments Lifecycle | 7 | All 7 | All 7 | `read/create/update/refresh/members:read` | — | `read/members:read` |
| Interactions / Follow-ups / Feedback | 12 | All 12 (incl. `read_internal`) | All 12 (incl. `read_internal`) | `interactions:read`, `followups:read`, `feedback:read` | `interactions:read/create/update`, `followups:read/create/update`, `feedback:read/create` | `interactions:read`, `feedback:read` |
| Support Tickets | 8 | All 8 | All 8 | `read`, `read_events` | 7 (no `import`) | `read` |
| Campaigns & Events | 8 | All 8 | All 8 | `read`, `read_events` | `read`, `read_events` | `read` |

- **Observed server-side checks:** All domain endpoints enforce `TenantPrincipal` + `require_permission` (verified across live Stage 6 API assertions: `viewerNoCampaignEvents403`, `agentNoCampaignCreate403`, `analystNoInternalNote`, `adminCanReadInternalNote`). Frontend gating is strictly UX-only.
- **Finding (Informational — Confirmed, Non-blocker — SEC-016):** `VIEWER` lacks `analytics:read` in the live 5-role catalog, whereas `SECURITY.md` §2 still shows the obsolete Phase 0 7-role table granting `viewer` analytics access (see §13).

---

## 5. Multi-Tenant Isolation & RLS / Database Security Findings

### Verified Live Against `customer360_test` (`customer360_app` Runtime Role)
- **Role privileges:** `('customer360_app', rolsuper=False, rolbypassrls=False, rolcreatedb=False, rolcreaterole=False, rolcanlogin=True)`.
- **Forced RLS:** `28` of `32` public tables enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`.
- **Tables without forced RLS (verified expected):** `['alembic_version', 'refresh_tokens', 'roles', 'users']` (global/user-scoped tables; `roles` has `SELECT` only).
- **Transaction-local context hygiene:** `backend/app/db/tenant.py:19-30` exclusively uses `set_config(..., true)` (`SET LOCAL`), automatically cleared on `COMMIT`/`ROLLBACK` — connection-pool safe.
- **Live cross-tenant probe (Stage 6 & 9):** `otherTenantCustomer404`, `otherTenantCampaign404`, `otherTenantTicket404`, `otherTenantSegment404` all returned `404`.
- **Composite tenant FKs:** Confirmed active across orders, transactions, segments, tickets, interactions, campaigns, audience members, campaign events, ML models, and predictions.

### Table Grants Matrix (`customer360_app`, Verified Live)
- **Append-only (`INSERT, SELECT` only):** `audit_logs`, `campaign_events`, `customer_predictions`, `support_ticket_events`.
- **No-DELETE (`INSERT, SELECT, UPDATE` only):** `campaigns`, `campaign_audience_members`, `customer_feedback`, `customer_segments`, `customer_segment_members`, `followups`, `interactions`, `ml_models`, `ml_monitoring_events`, `support_tickets`.
- **Read-only (`SELECT` only):** `roles`.
- **Full DML (`DELETE, INSERT, SELECT, UPDATE`):** Legacy/operational tables from Phases 2–4 (`customers`, `customer_identifiers`, `customer_merge_history`, `identity_match_reviews`, `ingestion_batches`, `ingestion_records`, `orders`, `order_items`, `organizations`, `organization_invitations`, `organization_memberships`, `refresh_tokens`, `source_systems`, `transactions`, `user_roles`, `users`).

- **SEC-014 (Low — Confirmed, Non-blocker; defense-in-depth): Phase 2–4 tables still grant `DELETE` to `customer360_app`**
  - **Component:** PostgreSQL `customer360_app` table grants (`alembic/versions/0002`–`0004`)
  - **Evidence:** Live `information_schema.role_table_grants` output above (`customers`, `customer_identifiers`, `customer_merge_history`, `identity_match_reviews`, `ingestion_batches`, `ingestion_records`, `orders`, `order_items`, `organizations`, `organization_invitations`, `organization_memberships`, `refresh_tokens`, `source_systems`, `transactions`, `user_roles`, `users`). Note `customer_merge_history` and `customers` use soft/reversible status updates in application services rather than SQL `DELETE`.
  - **Verification:** Query `information_schema.role_table_grants` where `grantee = 'customer360_app'`.
  - **Impact:** Broader DML privilege than strictly needed if an application SQL bug or DB credential leak occurred.
  - **Remediation:** Evaluate revoking `DELETE` on `customer_merge_history`, `customers`, `orders`, `transactions`, and `ingestion_batches` in Phase 9 Stage 2 after verifying no service paths require `DELETE`.
  - **RC Blocker:** No.

---

## 6. Audit-Log Integrity Findings

- **Verified:** `customer360_app` cannot `UPDATE` or `DELETE` `audit_logs` (live probe: `AUDIT_UPDATE_BLOCKED: InsufficientPrivilege`, `AUDIT_DELETE_BLOCKED: InsufficientPrivilege`).
- **Verified:** Audit events are written inside the same database transaction as business mutations (`backend/app/services/audit.py:56-77`), using Core `INSERT` without `RETURNING` so pre-org failed logins (`organization_id IS NULL`) stay unreadable by tenant callers.
- **Verified:** Raw ticket descriptions, interaction subjects/descriptions, and feedback text are omitted from audit metadata in Stages 3–5.

- **SEC-008 (Medium — Confirmed, Non-blocker): `sanitize_audit_metadata` and log `_sanitize_value` do not recurse into `list` values**
  - **Component:** `backend/app/services/audit.py:29-43`, `backend/app/core/logging.py:42-49`
  - **Evidence:** Both functions handle `dict` and `str`, then fall through to `return value` / `cleaned[key] = value` for `list` items.
  - **Verification:** Static inspection of `audit.py:29-43` and `logging.py:42-49`.
  - **Impact:** Conditional risk — if any future caller passes a list containing dicts with `password`/`token` keys or DSN strings, they would bypass redaction. *(No current Stage 1–5 call site was observed passing sensitive lists.)*
  - **Remediation:** Add list/tuple recursion in both sanitizers.
  - **RC Blocker:** No.

- **SEC-009 (Low — Confirmed, Non-blocker; operational gap): Audit log endpoint lacks pagination and filtering**
  - **Component:** `backend/app/api/v1/endpoints/organizations.py:182-190`, `backend/app/services/organization.py:689-698`
  - **Evidence:** Live `GET /api/v1/organizations/{id}/audit-logs` returns a raw `list` hard-capped at `.limit(100)` with no `page`/`page_size`, `action`, `actor_user_id`, or date-range filters.
  - **Verification:** Live `GET /api/v1/organizations/{oid}/audit-logs` returned `type=list len=4`; static inspection confirms `.limit(100)`.
  - **Impact:** Organizations with `>100` events cannot retrieve older audit entries via API.
  - **Remediation:** Add paginated, filterable query parameters (aligning with `API_SPECIFICATION.md`).
  - **RC Blocker:** No.

---

## 7. API Security Findings

### Verified Controls
- Malformed JSON (`{bad json`) → `422` (no stack trace).
- Invalid UUID (`/customers/not-a-uuid`) → `422`.
- Pagination abuse (`?page_size=1000`) → `422` (bounded `<= 100`).
- SQL injection literal (`?q=' OR 1=1 --`) → `200`, `total=0` (parameterized query).
- Safe error envelope with `X-Request-ID` header returned cleanly.

### Findings

- **SEC-002 (High — Confirmed, RC Blocker): Missing HTTP security response headers**
  - **Component:** `backend/app/main.py` / `backend/app/core/middleware.py`
  - **Evidence:** Live `GET /health/live` returned `None` for all five headers: `x-content-type-options`, `x-frame-options`, `referrer-policy`, `strict-transport-security`, `content-security-policy`.
  - **Verification:** Issue `GET /health/live` and inspect response headers.
  - **Impact:** Reduced browser defense-in-depth against MIME sniffing, clickjacking, referrer leakage, and protocol downgrade (when not added by reverse proxy).
  - **Remediation:** Add security-headers middleware on FastAPI (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, plus HSTS/CSP configured appropriately for production HTTPS & frontend deployment).
  - **RC Blocker:** **YES.**

- **SEC-003 (Medium — Confirmed, Conditional RC Blocker): CORS `allow_headers` omits `Idempotency-Key`**
  - **Component:** `backend/app/main.py:72-78`
  - **Evidence:** Live preflight `OPTIONS /api/v1/ingestion/upload` with `Origin: http://localhost:5173` and `Access-Control-Request-Headers: Authorization,Idempotency-Key` returned **`400 Bad Request`** with `ALLOW_HEADERS: Accept, Accept-Language, Authorization, Content-Language, Content-Type, X-Request-ID`.
  - **Verification:** Reproducible via `OPTIONS /api/v1/ingestion/upload` preflight request with `Idempotency-Key`.
  - **Impact:** Browser clients running on a separate origin (e.g., Vercel → Render) sending `Idempotency-Key` on uploads or ML batch requests will be blocked by CORS preflight. Same-origin deployments are unaffected.
  - **Remediation:** Add `"Idempotency-Key"` to `allow_headers` in `CORSMiddleware` (and add a preflight unit test).
  - **RC Blocker:** **Conditional** — blocks RC **when frontend and backend are deployed on separate origins and send `Idempotency-Key`**; non-blocker for strictly same-origin deployments.

---

## 8. Data Pipeline & File Ingestion Security Findings

### Verified Controls (`backend/app/services/ingestion/storage.py`, `data-engine/c360_data_engine/ingestion/file_inspector.py`)
- Strict `.csv`/`.xlsx` allowlist (rejects `.xlsm`, `.xls`, `.exe`, scripts).
- MIME signal check + magic bytes (`PK\x03\x04`, rejects OLE `\xd0\xcf\x11\xe0`).
- `vbaproject.bin` macro rejection.
- ZIP uncompressed size (`100 MB`) and compression ratio (`100x`) expansion guards.
- **`openpyxl` actively uses `defusedxml 0.7.1`** (`openpyxl.xml.DEFUSEDXML == True`, verified live).
- Private org-scoped storage (`<root>/<org_uuid>/<file_uuid>.<ext>`) with `is_relative_to` traversal checks and atomic `.tmp` rename.
- Streaming chunked processing (`1,000` rows/chunk), bounded `50,000` rows and `10 MB` file size.

### Findings

- **SEC-010 (Medium — Confirmed, Non-blocker): No ZIP entry-count limit in XLSX inspector**
  - **Component:** `data-engine/c360_data_engine/ingestion/file_inspector.py:157-197`
  - **Evidence:** Checks individual/total uncompressed bytes and ratio, but does not cap `len(zf.infolist())`.
  - **Verification:** Static inspection of `_check_xlsx_file`.
  - **Impact:** A crafted XLSX containing tens of thousands of tiny XML entries could bypass byte/ratio limits and spike CPU/memory parsing.
  - **Remediation:** Add a `max_entries` cap (e.g., `1,000` entries) inside `_check_xlsx_file`.
  - **RC Blocker:** No.

- **SEC-015 (Informational — Confirmed, Non-blocker): No antivirus/malware scanning; single-node local upload storage**
  - **Component:** `backend/app/services/ingestion/storage.py:1-7`
  - **Evidence:** No ClamAV/cloud scanner integration exists (`storage.py:1-7` explicitly documents single-instance local disk limitation).
  - **Verification:** Static inspection of `storage.py` and `ingestion_service.py`.
  - **Impact:** Uploaded files are not malware-scanned before storage; local disk storage does not share uploads across multiple horizontally scaled backend instances.
  - **Remediation:** Document as accepted limitation for local/portfolio deployment; swap `FileStorage` protocol to S3/GCS + async malware scan before multi-instance SaaS GA.
  - **RC Blocker:** No (local single-instance RC).

- **SEC-018 (Low — Confirmed, Non-blocker): CSV NUL-byte check only inspects first 64 KiB; CSV export neutralization N/A (no export endpoints yet)**
  - **Component:** `data-engine/c360_data_engine/ingestion/file_inspector.py:107-111`
  - **Evidence:** `sample = fh.read(65536)` checks `b"\x00" in sample` on the first chunk only (UTF-8 decoding streams the entire file).
  - **Verification:** Static inspection of `_check_csv_file`.
  - **Impact:** Embedded NUL bytes past byte 65,536 are not rejected by the NUL pre-check.
  - **Remediation:** Scan full stream if binary smuggling past byte 65,536 matters; neutralize `=`, `+`, `-`, `@` on any future CSV export.
  - **RC Blocker:** No.

---

## 9. ML & Artifact Security Findings

- **Verified:** All 10 production model eligibility invariants checked before cache lookup or deserialization (`backend/app/services/ml_model_loader.py:101-212`). `synthetic_test`/`benchmark`/inactive/failed/retired models are never served.
- **Verified:** SHA-256 checksum, byte size, symlink rejection, and org-scoped path containment checked before `joblib.load`; internal `artifact_key` paths never returned in API responses.
- **SEC-019 (Medium — Confirmed, Non-blocker for single-instance RC): `joblib.load` pickle trust boundary & single-node artifact disk**
  - **Component:** `backend/app/services/ml_model_loader.py:300-315`
  - **Evidence:** `joblib.load` uses Python pickle semantics (arbitrary code execution if both the DB checksum metadata *and* artifact file are attacker-controlled). Local `var/ml_artifacts` storage is single-instance only.
  - **Verification:** Static inspection of `ml_model_loader.py:300-315` and `config.py:98-99`.
  - **Impact:** Elevated blast radius if both database metadata and local artifact storage are compromised simultaneously; artifacts are not shared across horizontally scaled instances.
  - **Remediation:** Keep artifact volume strictly private/read-only to unauthorized processes; for multi-instance production, migrate to signed object storage (S3/GCS) and evaluate non-pickle serialization (e.g., ONNX/skops) in a future phase.
  - **RC Blocker:** No (single-instance RC).

---

## 10. Dependency & Supply-Chain Audit

### Frontend (`npm.cmd audit`, Executed Live)
- **Production/Runtime (`--omit=dev`): `1` High vulnerability**
- **SEC-004 (High — Confirmed, RC Blocker):** `zod <4.6.6` (`GHSA-mrhx-c7xc-m3w5`) — memory exhaustion while validating oversized constrained collections. Fix requires breaking upgrade to `zod@4.6.7`.
  - **Component:** `frontend/package.json` / `frontend/package-lock.json` (`zod`)
  - **Verification:** `npm.cmd audit --omit=dev` (executed live).
  - **Impact:** High-severity runtime denial-of-service advisory shipped inside the production bundle (`dist/`).
  - **Remediation:** Upgrade `zod` to `>=4.6.6` (`4.6.7`), verify form schemas, and re-run Vitest + `tsc` + Vite build.
  - **RC Blocker:** **YES.**
- **Dev-only dependencies (not bundled in `dist/`): `5` additional vulnerable packages (`2` Critical, `2` High, `1` Moderate; full `npm.cmd audit`: `6` vulnerabilities = `1` moderate, `3` high, `2` critical)**
  - **SEC-005 (Medium — Confirmed, Non-blocker; dev/CI only):** `5` dev-only vulnerable packages covering `5` distinct GHSA advisories (`2` Critical, `1` High, `2` Moderate): `tinypool <=2.1.1` (Critical — 2 RCE prototype-pollution advisories, `GHSA-5gmw-xhrv-c9v3`, `GHSA-85c8-ppgw-ccpr`), `vitest 0.0.95–4.1.10` (Critical — via `tinypool` & `@vitest/mocker`), `parse5 7.0.0–8.1.0` (High — DoS, `GHSA-wp8c-jm64-5g84`), `jsdom 20.0.0–27.0.0` (High — via `parse5`), and `@vitest/mocker <=4.1.11` (Moderate — 2 advisories, `GHSA-82fw-gwwq-j7x9`, `GHSA-qxg6-89mg-rqv8`). Fix requires breaking upgrades (`vitest@5.1.2`, `jsdom@31.3.0`).
  - **Component:** `frontend/package-lock.json` (`vitest`, `jsdom`, transitive `tinypool`, `parse5`, `@vitest/mocker`)
  - **Verification:** `npm.cmd audit` (executed live).
  - **Impact:** CI/developer environment exposure only; none of these packages ship in the production frontend bundle.
  - **Remediation:** Upgrade `vitest` and `jsdom` dev dependencies when compatible with Vite/React Testing Library.
  - **RC Blocker:** No (dev-only).

### Backend (`pip check` & `pip list --outdated`)
- `pip check`: **`No broken requirements found.`**
- **SEC-017 (High — Unverified verification gap, NOT a confirmed vulnerability; RC verification gate):**
  - **Component:** `backend/requirements.lock` / Python runtime dependency supply chain
  - **Evidence:** `pip-audit` is **not installed** in `backend/.venv`, so automated CVE database scanning of `backend/requirements.lock` could not be executed.
  - **Verification:** Attempted invocation inside `backend/.venv` returned `pip-audit NOT INSTALLED`.
  - **Impact:** Unknown — absence of `pip-audit` means Python dependency CVEs are **unverified** (neither confirmed present nor confirmed absent).
  - **Remediation:** Install/run `pip-audit -r backend/requirements.lock` in an isolated tool environment or CI step before RC sign-off and triage any reported advisories.
  - **RC Blocker:** **YES (verification gate)** — must be executed before RC approval, even though it is not a confirmed vulnerability.
- Minor outdated packages observed (`fastapi 0.168.4 → 0.170.3`, `SQLAlchemy 2.0.59 → 2.1.10`, `pandas 2.3.3 → 3.1.2`, `numpy 2.5.5 → 2.6.0`, `psycopg 3.3.10 → 3.3.11`, `mypy 1.20.2 → 2.5.0`, etc.). No upgrades applied in Stage 1.

---

## 11. Reliability & Performance Findings

**Environment:** `Windows-11-10.0.26200-SP0`, `4` logical CPUs, local Docker PostgreSQL 17, `TestClient` against `customer360_test`.  
**Synthetic dataset:** `500` customers, `1,500` orders, `1,500` interactions, `500` campaign events (cleaned up immediately afterward).  
*(Single warm sample — indicative micro-measurement only, NOT a production load benchmark.)*

| Endpoint | Latency (`ms`) | Notes |
|---|---:|---|
| `GET /api/v1/customers?page=1&page_size=25` | `35.7` | Indexed org-scoped list |
| `GET /api/v1/customers/{id}/history?page=1&page_size=25` | `149.6` | 10-source `UNION ALL` + `CANONICAL_CUSTOMER_CTE` |
| `GET /api/v1/analytics/overview` | `224.0` | Multi-metric analytics CTEs |
| `GET /api/v1/campaigns/{id}/summary` | **`614.4`** | Runs `CANONICAL_CUSTOMER_CTE` **twice** in two separate SQL statements! |

- **SEC-020 (Medium — Confirmed code pattern; performance observation, NOT yet a reproduced load defect; Non-blocker):**
  - **Component:** `backend/app/services/campaign_service.py` (`compute_campaign_summary`)
  - **Evidence:** **Code pattern confirmed:** `compute_campaign_summary` executes two separate SQL queries that each materialize `CANONICAL_CUSTOMER_CTE`. **Performance observation (single warm sample, not a multi-run benchmark):** `614.4 ms` on `500` events / `500` customers (`4`-CPU local Windows Docker PG 17). No repeated percentile runs or `EXPLAIN (ANALYZE, BUFFERS)` plan capture were executed, so latency under production hardware/load is **not** confirmed as a reproducible performance defect.
  - **Verification:** Single `TestClient` timing call against `customer360_test` + static inspection of `campaign_service.py`.
  - **Impact:** Likely unnecessary duplicate CTE work on larger organizations, increasing response latency and DB CPU.
  - **Remediation:** Combine total + per-type aggregates into a single query (e.g., `GROUPING SETS` or computing totals from a single CTE scan / Python summing across the 7 fixed event types) and validate with `EXPLAIN (ANALYZE, BUFFERS)` in Phase 9 Stage 2+.
  - **RC Blocker:** No.

---

## 12. Test Coverage & Regression Baseline

Baseline executed at commit `2a21c37` (unchanged code; zero edits since):
- Backend: `141 passed, 0 failed, 0 skipped, 7 warnings` (**`89%`** coverage; `9,162` stmts)
- ML: `30 passed, 5 warnings` · `data-engine`: `7 passed` · Phase 0: `9 passed, 1 skipped`
- Frontend: `tsc` `0` errors · ESLint `0` errors, `0` warnings · Vitest `10 files, 42 passed` · Vite build clean
- Browser acceptance: 10/10 workflows, 5/5 roles, `1366×768` & `390×844` `overflow: false`, `0` console/page/network errors

**Identified Test Gaps:**
- No automated tests for: HTTP security headers, CORS preflight with `Idempotency-Key`, rate limiting (`429`), login timing parity, `list`-nested secret redaction in audit/logs, XLSX ZIP entry-count limit, or `staging` config validation.
- No automated load/concurrency test for `customer_history` / `campaign_summary` / `analytics/overview` at 10k+ rows.
- `campaign_service.py` (`75%`), `feedback_service.py` (`66%`), `interaction_loader.py` (`65%`), `support_ticket_loader.py` (`68%`), and `profile_service.py` (`63%`) have untested defensive/filter branches.

---

## 13. Documentation Inconsistencies & DPDP Act 2023 Readiness

- **SEC-016 (Informational — Confirmed, Non-blocker; documentation drift):**
  - **Component:** `docs/security/SECURITY.md`, `docs/api/API_SPECIFICATION.md`, `backend/app/main.py:61`
  - **Evidence:**
    - `docs/security/SECURITY.md` line 4 still states `0.8.0-stage2` and §2 lists the obsolete Phase 0 7-role table instead of the live 5-role / 68-permission model; §9 checklist items remain unchecked.
    - `docs/api/API_SPECIFICATION.md` §3.15 documents `/admin/audit-logs` with filters/pagination, whereas live API is `GET /api/v1/organizations/{id}/audit-logs` (`.limit(100)`, no filters/pagination).
    - `backend/app/main.py:61` still sets FastAPI OpenAPI description to `"Phase 1 Core Backend Foundation"`.
  - **Verification:** Direct comparison of live OpenAPI / `permissions.py` against cited documentation files.
  - **Impact:** Misleading guidance for operators, auditors, and integrators.
  - **Remediation:** Sync `SECURITY.md`, `API_SPECIFICATION.md`, and `main.py` description with the live implementation in Phase 9 Stage 2+.
  - **RC Blocker:** No.
- **DPDP Act, 2023 Readiness (No legal compliance claimed):**
  - **Present foundations:** Tenant isolation, RBAC, audit logging, `organizations.retention_days` column, data minimization guidance.
  - **Missing before commercial launch (requires formal legal counsel):** Consent capture/withdrawal records, customer PII export & anonymization execution workflows (`FR-049`), automated purge job honoring `retention_days`, Data Principal grievance workflow, breach-notification runbook, and cross-border hosting region review (CERT-In 2022 log-retention alignment if serving India).

---

## 14. Consolidated Risk Register

**Totals check:** `20` unique IDs (`SEC-001`–`SEC-020`) = `0` Critical + `4` High (`3` confirmed, `1` unverified gate) + `10` Medium (`10` confirmed) + `4` Low (`4` confirmed) + `2` Informational (`2` confirmed). Total confirmed = `19`; unverified = `1` (`SEC-017`). RC Blockers = `4` unconditional (`SEC-001`, `SEC-002`, `SEC-004`, `SEC-017` verification gate) + `2` conditional (`SEC-003`, `SEC-013`).

| ID | Severity | Component | Summary | Status | RC Blocker? |
|---|---|---|---|---|:---:|
| SEC-001 | **High** | Auth / Ingestion API | No rate limiting (`12/12` rapid logins → `401`) | Confirmed | **YES** |
| SEC-002 | **High** | HTTP Middleware | Zero security response headers (`nosniff`, `DENY`, `CSP`, `HSTS`, `Referrer-Policy`) | Confirmed | **YES** |
| SEC-003 | Medium | CORS (`main.py:77`) | `Idempotency-Key` missing from `allow_headers` (`400` preflight) | Confirmed | Conditional (cross-origin + `Idempotency-Key`) |
| SEC-004 | **High** | Frontend runtime dep | `zod <4.6.6` (`GHSA-mrhx-c7xc-m3w5` memory exhaustion) | Confirmed | **YES** |
| SEC-005 | Medium | Frontend dev deps | 5 dev-only packages / 5 GHSAs (`tinypool` & `vitest` Crit, `parse5` & `jsdom` High, `@vitest/mocker` Mod) | Confirmed | No (dev-only) |
| SEC-006 | Medium | Auth (`auth.py:189`) | Login timing gap (`17.9 ms` unknown vs `184.6 ms` existing) | Confirmed | No (Rec. RC) |
| SEC-007 | Medium | Auth (`auth.py:165`) | Registration returns `409 EMAIL_ALREADY_EXISTS` | Confirmed | No (SaaS GA) |
| SEC-008 | Medium | Audit / Logging | Sanitizer does not recurse into `list` values | Confirmed | No |
| SEC-009 | Low | Audit API | `/audit-logs` hard-capped at `100`, no filters/pagination | Confirmed | No |
| SEC-010 | Medium | XLSX Inspector | No ZIP entry-count limit (`len(zf.infolist())`) | Confirmed | No |
| SEC-011 | Medium | Frontend Auth | `refresh_token` in `sessionStorage` vs `HttpOnly; Secure` cookie | Confirmed | No (SaaS GA) |
| SEC-012 | Low | Auth Sessions | No `jti` denylist (15 min TTL); inactive member strips org context | Confirmed | No |
| SEC-013 | Medium | Config (`staging`) | `staging` allows wildcard CORS `*` and enables OpenAPI docs | Confirmed | Conditional (internet-facing `staging`) |
| SEC-014 | Low | DB Grants | Legacy Phase 2–4 tables still grant `DELETE` to `customer360_app` | Confirmed | No |
| SEC-015 | Informational | Ingestion Storage | No antivirus scanning; local disk is single-instance | Confirmed | No (local RC) |
| SEC-016 | Informational | Docs / OpenAPI meta | Stale `SECURITY.md`, `API_SPECIFICATION.md` `/admin/audit-logs`, `main.py` title | Confirmed | No |
| SEC-017 | **High** *(verification gap)* | Python Supply Chain | `pip-audit` not installed — Python CVEs **unverified** (not a confirmed vulnerability) | **Unverified** | **YES (verify before RC)** |
| SEC-018 | Low | CSV Inspector | NUL-byte check inspects first 64 KiB only | Confirmed | No |
| SEC-019 | Medium | ML Loader | `joblib.load` pickle trust boundary; local artifact disk single-instance | Confirmed | No (single-instance) |
| SEC-020 | Medium | Campaign Summary | Double `CANONICAL_CUSTOMER_CTE` confirmed; `614.4 ms` single sample (not load-benchmarked) | Confirmed (pattern) / Observation (latency) | No |

---

## 15. Prioritized Remediation Order (For Phase 9 Stage 2+)

1. **RC Blockers:** `SEC-001` (rate limiting), `SEC-002` (security headers), `SEC-004` (`zod` upgrade + regression test), and `SEC-017` (run `pip-audit` verification gate against `requirements.lock` — *not* a confirmed vulnerability). Conditional blockers: `SEC-003` (required for cross-origin deployments sending `Idempotency-Key`) and `SEC-013` (required if `APP_ENV=staging` is internet-facing or reachable by untrusted clients).
2. **High-Value Quick Fixes:** SEC-003 (add `Idempotency-Key` to CORS `allow_headers`), SEC-006 (dummy Argon2id verify on unknown email), SEC-013 (lock down `staging` CORS/OpenAPI), SEC-008 (list recursion in sanitizers), SEC-010 (XLSX entry-count cap), SEC-020 (single-query `compute_campaign_summary`).
3. **Hardening & Hygiene:** SEC-009 (paginated/filtered `/audit-logs`), SEC-014 (review/revoke `DELETE` on append/soft-delete tables), SEC-005 (upgrade `vitest`/`jsdom` dev deps), SEC-016 (sync `SECURITY.md`/`API_SPECIFICATION.md`/`main.py`).
4. **Pre-Commercial SaaS GA:** SEC-007 (enumeration-safe signup), SEC-011 (`HttpOnly; Secure` cookie refresh token), SEC-015/SEC-019 (S3/GCS + malware scanning + non-pickle evaluation), DPDP Act legal review & `FR-049` anonymization workflow.

---

## 16. Explicitly Unverified Areas

- **Python package CVEs** (`pip-audit` not installed; offline/unverified).
- **Load/stress testing** beyond 500-customer single-sample synthetic benchmark.
- **External penetration testing / DAST** (e.g., OWASP ZAP) and TLS/reverse-proxy configuration (Vercel/Render not deployed).
- **Concurrent multi-process DB pool exhaustion** under sustained traffic.
- **External Mermaid CLI (`mmdc`) diagram rendering** (not installed on host).
- **Formal DPDP Act, 2023 & CERT-In 2022 legal review.**
