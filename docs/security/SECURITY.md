# Security Architecture & Privacy Governance

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.9.0-rc (Phases 1–8 Implemented; Phase 9 Security & Release Candidate Hardening Complete)  
**Status:** Active Security Baseline — see [PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md](../phase-9/PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md), [PHASE_9_STAGE_1_SECURITY_READINESS_AUDIT.md](../phase-9/PHASE_9_STAGE_1_SECURITY_READINESS_AUDIT.md), [PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md](../phase-9/PHASE_9_STAGE_2_SECURITY_HARDENING_REPORT.md), [PHASE_2_SECURITY_DESIGN.md](../phase-2/PHASE_2_SECURITY_DESIGN.md), [PHASE_3_SECURITY_REVIEW.md](../phase-3/PHASE_3_SECURITY_REVIEW.md), [PHASE_4_SECURITY_REVIEW.md](../phase-4/PHASE_4_SECURITY_REVIEW.md), [PHASE_6_SECURITY_REVIEW.md](../phase-6/PHASE_6_SECURITY_REVIEW.md), [PHASE_7_ML_SECURITY_AND_RLS.md](../phase-7/PHASE_7_ML_SECURITY_AND_RLS.md), and [PHASE_7_INFERENCE_SECURITY.md](../phase-7/PHASE_7_INFERENCE_SECURITY.md).

> **Disclaimer:** Documentation and automated tests alone do **not** establish legal compliance or security certification. Formal legal review, external penetration testing/DAST, and production infrastructure verification are required before handling real customer personal data in production.

---

## 1. Authentication vs. Authorization

| Concern | Definition | Customer 360 Mechanism |
|---|---|---|
| **Authentication (AuthN)** | Verifies *who* the caller is | Email + password verified via **Argon2id** (`memory=65536 KiB, time_cost=3, parallelism=4`) + dummy Argon2id verification on unknown emails (`SEC-006`); short-lived **JWT access tokens** (`15 min`, explicit HS256/384/512 allowlist, `iss`/`aud`/`jti`/`exp`) + SHA-256-hashed, row-locked, rotating **refresh tokens** with family reuse detection |
| **Authorization (AuthZ)** | Verifies *what* the caller may access | Server-side **RBAC** (`5` roles, `68` fine-grained permissions in `backend/app/core/permissions.py` synced 1:1 to PostgreSQL `roles.permissions_json`) combined with mandatory active `organization_memberships` re-validation and forced PostgreSQL **Row-Level Security (RLS)** |

---

## 2. Role-Based Access Control (RBAC) Matrix (Live 5-Role / 68-Permission Model)

| Domain / Permission Group | Perms | `OWNER` (`68`) | `ADMIN` (`67`) | `ANALYST` (`24`) | `SUPPORT_AGENT` (`23`) | `VIEWER` (`12`) |
|---|:---:|---|---|---|---|---|
| Org / Members / Roles / Audit | 9 | All 9 | 8 (no `org:transfer_ownership`) | `org:read`, `roles:read` | `org:read`, `roles:read` | `org:read` |
| Analytics & Support Foundation | 2 | Both | Both | `analytics:read` | `support:read` | None |
| Source Systems & Ingestion | 9 | All 9 | All 9 | `source_systems:read`, `ingestion:read`, `ingestion:errors:read` | None | `source_systems:read`, `ingestion:read` |
| Customers / Reviews / Merges | 9 | All 9 | All 9 | `customers:read/search`, `identity_reviews:read` | `customers:read/search`, `identity_reviews:read` | `customers:read/search` |
| ML Registry / Inference / Monitoring | 4 | All 4 | All 4 | `ml:read`, `ml:train`, `ml:predict` | None | `ml:read` |
| Segments Lifecycle | 7 | All 7 | All 7 | `read/create/update/refresh/members:read` | None | `read/members:read` |
| Interactions / Follow-ups / Feedback | 12 | All 12 (incl. `read_internal`) | All 12 (incl. `read_internal`) | `interactions:read`, `followups:read`, `feedback:read` | `interactions:read/create/update`, `followups:read/create/update`, `feedback:read/create` | `interactions:read`, `feedback:read` |
| Support Tickets | 8 | All 8 | All 8 | `read`, `read_events` | 7 (no `import`) | `read` |
| Campaigns & Events | 8 | All 8 | All 8 | `read`, `read_events` | `read`, `read_events` | `read` |

Frontend UI hides disallowed actions strictly for usability; **FastAPI backend dependencies remain the sole enforcement authority.**

---

## 3. Password, Token, Registration & Session Security

1. **Password Hashing:** **Argon2id** (`argon2-cffi` defaults) with automatic `password_needs_rehash` upgrades and process-initialized dummy verification (`verify_dummy_password`) when an account does not exist (`SEC-006`). Observed timing convergence is empirical only — cryptographic constant-time execution is not claimed.
2. **JWT Access Tokens:** Explicit algorithm allowlist (`HS256`/`HS384`/`HS512`), `require=["sub","type","jti","iss","aud","iat","exp"]`, issuer/audience validation, zero PII/password claims, `15 min` default TTL. *Known limitation (`SEC-012`):* no server-side `jti` denylist; copied access tokens remain usable for non-revoked org checks until expiry.
3. **Refresh Tokens:** 256-bit CSPRNG opaque tokens stored solely as SHA-256 hex digests; `SELECT ... FOR UPDATE` atomic rotation; reuse of any rotated/revoked token revokes the entire `token_family_id`.
4. **Browser Token Handling:** `access_token` is held strictly in JS memory. `refresh_token` is stored in `sessionStorage` (*known trade-off `SEC-011`*: migrate to `HttpOnly; Secure; SameSite` cookies before commercial SaaS GA).
5. **Registration Non-Enumeration (`SEC-007`):** Duplicate email and duplicate workspace slug return identical generic `409 REGISTRATION_UNAVAILABLE` responses while logging `conflict_reason` internally without PII/secrets. *Residual caveat:* synchronous token-issuing registration still exhibits a `201` vs. `409` status oracle until an email-verification `202 Accepted` flow is introduced.
6. **Password Reset / Recovery:** Not implemented in the current release.

---

## 4. Multi-Tenant Data Isolation (Tenant Isolation & Least-Privilege DB Controls)

Defense-in-depth across three layers:

1. **API & Service Layer:** `organization_id` is derived exclusively from the verified JWT `org_id` claim + live `organization_memberships (status='active')` lookup; client-supplied `X-Organization-ID` headers, query params, or bodies are never trusted.
2. **Repository & Query Layer:** Every tenant query filters explicitly on `organization_id`; visibility and role checks (`internal_note`, `campaign_events`) are pushed down into SQL before `COUNT(*)`, search, and pagination.
3. **PostgreSQL 17 Layer (`customer360_app` non-superuser, `NOBYPASSRLS`):**
   - **`28/28` tenant-owned tables** enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` using transaction-local `set_config(..., true)` (`SET LOCAL`, pool-safe).
   - **Global pre-auth / system tables (no RLS, intentional):** `alembic_version`, `roles` (`SELECT` only), `users`, `refresh_tokens`, `rate_limit_buckets`.
   - **Composite tenant foreign keys** (`(id, organization_id)`) prevent cross-tenant links even when bypassing the API.
   - **Append-only tables (`SELECT, INSERT` only):** `audit_logs`, `campaign_events`, `customer_predictions`, `support_ticket_events`.
   - **No-`DELETE` tables (`SELECT, INSERT, UPDATE` only):** Phase 7–8 tables plus 13 legacy Phase 2–4 tables hardened via migration `0013_phase9_db_privileges` (`customers`, `customer_identifiers`, `customer_merge_history`, `identity_match_reviews`, `ingestion_batches`, `orders`, `order_items`, `transactions`, `organizations`, `organization_invitations`, `refresh_tokens`, `source_systems`, `users`).
   - **Explicit `DELETE` retained strictly where runtime requires it:** `user_roles`, `organization_memberships`, `ingestion_records`, `rate_limit_buckets`.

---

## 5. API, Rate Limiting, Headers, CORS & Staging Controls

- **Rate Limiting (`SEC-001`):** Atomic PostgreSQL-backed fixed-window limiter (`rate_limit_buckets`, migration `0012_phase9_rate_limits`) with HMAC-SHA256 hashed bucket keys (zero plaintext IPs/emails), independent short committed transactions (rejected `401`/`409`/`413` requests still count), HTTP `429 RATE_LIMIT_EXCEEDED` + `Retry-After`, and fail-closed `503` on DB error. Defaults: login `20/60s` (IP) & `5/60s` (IP+email), register `10/300s` (IP), refresh `30/60s` (IP), upload & retry `20/300s` per verified `(org_id, user_id)`. `InMemoryRateLimiter` is forbidden in `staging`/`production`.
- **Proxy Trust:** `TRUST_PROXY_HEADERS` defaults `false`; `X-Forwarded-For` is parsed right-to-left only when the direct socket peer matches `TRUSTED_PROXY_CIDRS`.
- **Security Response Headers (`SEC-002`):** Pure-ASGI `SecurityHeadersMiddleware` plus `apply_security_headers()` inside Starlette's unhandled-`500` handler emit `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, strict API CSP (`default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`; scoped `DOCS_UI_CSP` only on non-prod `/docs`/`/redoc`), and `Strict-Transport-Security: max-age=31536000; includeSubDomains` by default in `staging`/`production` (disabled in local HTTP `development`/`test`).
- **CORS (`SEC-003`):** Explicit validated `http://`/`https://` origins; wildcard `*` rejected with `CORS_ALLOW_CREDENTIALS=true` in all environments and unconditionally in `staging`/`production`; `allow_headers` includes `Idempotency-Key`; `expose_headers` includes `X-Request-ID` and `Retry-After`.
- **Staging & Production Defaults (`SEC-013`):** `staging` rejects `DEBUG=true`, empty/`*` CORS, `RATE_LIMIT_ENABLED=false`, and `RATE_LIMIT_BACKEND="memory"`, and defaults `OPENAPI_ENABLED=false` (opt-in only; permanently forbidden `true` in `production`).

---

## 6. Input, File Upload, Logging, Audit & ML Artifact Security

- **Input & SQL Safety:** Strict Pydantic v2 `extra="forbid"`, UUID parsing, bounded pagination, and parameterized SQLAlchemy 2.x queries exclusively.
- **File Ingestion (`SEC-010`, `SEC-015`, `SEC-018`):** `.csv`/`.xlsx` allowlist, MIME signal + magic bytes (`PK\x03\x04`, rejects OLE), macro (`vbaproject.bin`) rejection, `defusedxml 0.7.1` active in `openpyxl`, ZIP uncompressed size (`100 MB`), compression ratio (`100×`), and **entry-count cap (`1,000` default via `XLSX_MAX_ENTRIES`)**, **full-stream CSV NUL-byte scanning**, `10 MB`/`50,000` row bounds, server-generated org-scoped paths, and pre-`resolve()` symlink rejection. *Limitation (`SEC-015`):* no antivirus/malware scanner integrated; local disk storage is single-instance only.
- **Logging & Audit Sanitization (`SEC-008`, `SEC-009`):** Both `core/logging.py` and `services/audit.py` recursively sanitize nested `dict`, `list`, `tuple`, and `set` values with depth truncation (`12` levels), redacting secrets, tokens, DSN credentials, and Bearer headers while preserving `X-Request-ID`. `GET /api/v1/organizations/{organization_id}/audit-logs` supports `action`, `resource_type`, `actor_user_id`, `date_from`, `date_to`, `limit` (`1..500`), and `offset` (`>=0`).
- **ML Artifact Trust Boundary (`SEC-019`):** All 10 production eligibility invariants are verified before cache lookup or `joblib.load`. `synthetic_test`/`benchmark`/inactive/failed/retired models are never served. Pre-`resolve()` symlink checks enforce tenant directory containment alongside SHA-256 checksum and byte-size checks. *Limitation:* `joblib.load` retains pickle semantics if both DB checksum metadata and local disk are compromised; local `var/ml_artifacts` is single-instance only.

---

## 7. Secrets Management, Backups, Monitoring & Incident Response Assumptions

- **Secrets:** Environment variables / cloud secret stores only; `.env` is Git-ignored and `.env.example` contains placeholders only. Continuous secret-pattern scanning (`scripts/validate_docs.py`).
- **Transit & At-Rest Encryption:** Enforce HTTPS/TLS 1.2+ across Frontend ↔ Backend ↔ Managed PostgreSQL in Phase 10; leverage AES-256 managed DB encryption-at-rest.
- **Backups & Recovery:** Phase 10 must enable automated daily backups + PITR on Managed PostgreSQL and execute a documented restore drill prior to real customer onboarding.
- **Monitoring & Incident Response:** Structured UTC JSON logs (`X-Request-ID`, zero PII/secrets), `/health/live` & `/health/ready`, append-only `audit_logs`, ML drift/performance monitoring (`ml_monitoring_events`), and rate-limit warnings (`app.security.rate_limit`). Production alerting, uptime probes, log aggregation, and an on-call breach-response runbook (aligned with CERT-In 2022 timelines where applicable) are required in Phase 10.

---

## 8. Privacy & India DPDP Act 2023 Readiness *(Technical vs. Legal)*

| Privacy Area | Technical Foundation Present | Remaining Gap Before Commercial Launch |
|---|---|---|
| Personal data inventory | `users`, `customers`, `customer_identifiers`, `interactions`, `support_tickets`, `campaign_events`, `ingestion_records` documented in ERD | Formal RoPA / Data Fiduciary vs. Data Processor contract mapping |
| Data minimization | No Aadhaar/PAN/SSN/card PAN/biometrics; PII excluded from JWTs, logs, audits, ML monitoring, rate-limit buckets | Review free-text notes/ticket descriptions operational policy |
| Purpose limitation & consent | Tenant-scoped B2B model | Explicit consent capture, notice text, and withdrawal ledger |
| Retention & deletion | `organizations.retention_days` column; `FR-049` implemented (`GET /customers/{id}/export`, `POST /customers/{id}/anonymize`, `ORG_UPDATE` gated, deterministic non-PII token, hashed audit reason, explicit free-text/staging disclosures) | Automated purge job honoring `retention_days`; manual/automated scrubbing policy for free-text notes/tickets, staging payloads, and merge snapshots |
| Access control & breach response | Forced RLS, RBAC, append-only audits, rate limiting, secret redaction | Formal grievance officer workflow, breach-notification playbook, cross-border region review |

**No claim of legal compliance is made.** Formal legal counsel review of the **DPDP Act, 2023**, **IT Act/SPDI Rules**, **CERT-In Directions (2022)**, and cross-border hosting regions (Vercel/Render/Managed PostgreSQL) is mandatory before processing real Indian personal data.

---

## 9. Phase 9 Security Verification Checklist

- [x] Argon2id hashing + dummy verify on unknown login accounts tested (`SEC-006`).
- [x] JWT secret validation, short TTL, refresh rotation, and family reuse detection verified.
- [x] RBAC negative `401`/`403` tests executed across all 5 roles and 14 domains (Stage 5).
- [x] Cross-tenant API + direct PostgreSQL RLS + composite FK + `DELETE` revocation verified (`0013_phase9_db_privileges`).
- [x] PostgreSQL-backed rate limiting tested atomically under concurrency (`SEC-001`).
- [x] Security response headers verified on `200`/`404`/`422`/`429`/`500`/`OPTIONS`/`/docs` (`SEC-002`).
- [x] Strict CORS with `Idempotency-Key` & wildcard+credentials rejection verified (`SEC-003`, `SEC-013`).
- [x] Recursive nested `dict`/`list`/`tuple` log and audit sanitization verified (`SEC-008`).
- [x] Upload guards: extension, MIME, magic bytes, `defusedxml`, ZIP size/ratio/**entry cap**, **full-file CSV NUL scan**, symlink ban (`SEC-010`, `SEC-018`).
- [x] `npm audit` (`0 vulnerabilities`) and `pip-audit 2.10.1` (`0 known vulnerabilities`) executed (`SEC-004`, `SEC-005`, `SEC-017`).
- [x] Zero hardcoded secrets scanned (`validate_docs.py`).
- [ ] External penetration testing / DAST & production TLS/CSP proxy verification (Phase 10).
- [ ] `HttpOnly; Secure` refresh cookies (`SEC-011`) & async email-verification `202` signup flow (`SEC-007` status oracle) (commercial SaaS GA).
- [ ] Malware scanning / object storage (`SEC-015`/`SEC-019`) & formal DPDP Act legal review (commercial SaaS GA).
