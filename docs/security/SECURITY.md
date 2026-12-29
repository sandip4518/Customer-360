# Security Architecture & Privacy Governance

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.8.0-stage2 (Phases 1–7 + Phase 8 Stage 2 Implemented; Phase 8 Stages 3–6 & Phase 9 Planned)  
**Status:** Active Security Baseline — see [PHASE_2_SECURITY_DESIGN.md](../phase-2/PHASE_2_SECURITY_DESIGN.md), [PHASE_3_SECURITY_REVIEW.md](../phase-3/PHASE_3_SECURITY_REVIEW.md), [PHASE_4_SECURITY_REVIEW.md](../phase-4/PHASE_4_SECURITY_REVIEW.md), [PHASE_6_SECURITY_REVIEW.md](../phase-6/PHASE_6_SECURITY_REVIEW.md), and [PHASE_7_ML_SECURITY_AND_RLS.md](../phase-7/PHASE_7_ML_SECURITY_AND_RLS.md).

> **Disclaimer:** Documentation alone does **not** establish legal compliance or security certification. Formal legal review, penetration testing, and runtime verification are required before handling real customer personal data in production.

---

## 1. Authentication vs. Authorization

| Concern | Definition | Customer 360 Mechanism |
|---|---|---|
| **Authentication (AuthN)** | Verifies *who* the caller is | Email + password verified via **Argon2id**; short-lived signed **JWT access tokens** (15–30 min) + revocable **refresh tokens** |
| **Authorization (AuthZ)** | Verifies *what* the caller may access | Server-side **RBAC** (`roles` + `permissions_json`) combined with mandatory **tenant isolation** (`organization_id`) checked against active `organization_memberships` |

---

## 2. Role-Based Access Control (RBAC) Matrix

| Capability | `org_admin` | `data_engineer` | `data_analyst` | `crm_manager` | `support_agent` | `marketing_analyst` | `viewer` |
|---|---|---|---|---|---|---|---|
| Manage org settings & members | YES | NO | NO | NO | NO | NO | NO |
| View audit logs | YES | NO | NO | NO | NO | NO | NO |
| Register sources & upload imports | YES | YES | YES | NO | NO | NO | NO |
| Search & view customers / profile | YES | YES | YES | YES | YES | YES | YES |
| Create / edit customers & identifiers | YES | YES | NO | YES | NO | NO | NO |
| Resolve manual identity reviews | YES | YES | NO | YES | NO | NO | NO |
| Reverse customer merge | YES | NO | NO | YES | NO | NO | NO |
| View core analytics & data quality | YES | YES | YES | YES | NO | YES | YES |
| View / manage segments & predictions | YES | YES | YES | NO | NO | YES | NO |
| Anonymize customer PII | YES | NO | NO | NO | NO | NO | NO |

Frontend UI hides disallowed actions purely for usability; **FastAPI backend dependencies remain the sole enforcement authority.**

---

## 3. Password & Token Strategy

1. **Password Hashing:** Use **Argon2id** (`argon2-cffi` / `pwdlib[argon2]` in Phase 1). Never use MD5, SHA-1, unsalted SHA-256, or plaintext storage.
2. **JWT Access Tokens:** Signed using a strong secret/key loaded from environment variables (`HS256` with >= 256-bit random secret or asymmetric `RS256`/`EdDSA` for multi-service evolution). Claims: `sub` (user UUID), `org_id` (active org UUID), `type: "access"`, `jti`, `iat`, `exp`.
3. **Refresh Tokens:** Stored as hashed token records (or tracked session IDs) so logout, password change, and member suspension revoke refresh capability immediately. Rotate refresh tokens on use to detect replay.
4. **Browser Token Handling:** Prefer `HttpOnly`, `Secure`, `SameSite=Lax` cookies for refresh tokens in deployed environments (Vercel + Render requires careful cross-site CORS/cookie alignment), keeping short-lived access tokens in memory rather than `localStorage` where practical.
5. **Login Enumeration Protection:** Return identical generic error messages (`"Invalid email or password"`) regardless of whether the email exists.

---

## 4. Multi-Tenant Data Isolation

Defense-in-depth across three layers:

1. **API & Service Layer:** Derive `organization_id` exclusively from verified JWT + active `organization_memberships`. Never trust a client-provided `organization_id` in body, path, or query string.
2. **Repository Layer:** Every tenant-scoped SQLAlchemy base repository method requires `organization_id` explicitly and appends `WHERE organization_id = :org_id`.
3. **Database Layer:**
   - Every tenant-owned table has `organization_id UUID NOT NULL`.
   - Composite unique keys `(id, organization_id)` and composite foreign keys prevent cross-tenant linking (e.g., an Order in Org A cannot reference a Customer in Org B).
   - **PostgreSQL Row-Level Security (RLS) Evaluation (Phase 2/9):** Evaluate enabling RLS policies using `SET LOCAL app.current_org_id = '<uuid>'` inside database transaction middleware using a non-superuser application DB role. Benefits: catches accidental omitted `WHERE` filters. Trade-offs: requires strict session variable hygiene with connection pooling and careful migration handling.

---

## 5. Application & Input Security

- **CORS Configuration:** Explicit allowlist of origins via `CORS_ALLOWED_ORIGINS` env var; **never** `allow_origins=["*"]` with credentials enabled.
- **Input Validation:** Strict Pydantic models with `extra="forbid"` where appropriate, length limits, UUID parsing, allowlisted sort columns, and regex/format validators.
- **SQL Injection Prevention:** Exclusively parameterized SQLAlchemy 2.x statements. Never concatenate or f-string user input into SQL.
- **File Upload Security (`FR-015`, `FR-016`, `NFR-012`):**
  - Allowlist extensions (`.csv`, `.xlsx` only); reject `.xlsm`, `.xls`, executables, scripts.
  - Validate content/MIME signature (not filename extension alone).
  - Enforce max size (default `10 MB`) and max row cap per synchronous upload.
  - Store uploads outside web-serving roots with server-generated UUID filenames (never trust user filename paths; prevents path traversal).
  - Never evaluate Excel formulas or macros (`openpyxl` with `read_only=True, data_only=True`).
  - Neutralize CSV formula injection (`=`, `+`, `-`, `@`, tab, CR) on any future CSV export.
- **Rate Limiting:** Apply rate limits on auth endpoints (`/auth/login`, `/auth/register`, `/auth/refresh`) and upload endpoints (e.g., `slowapi` or reverse-proxy limits in Phase 9).

---

## 6. Secrets Management, Encryption, Backups & Recovery

- **Secrets:** Managed exclusively via environment variables / cloud platform secret stores (Render Environment Variables, Vercel Encrypted Env Vars). `.env` is excluded via `.gitignore`; `.env.example` holds placeholder values only.
- **Encryption in Transit:** Enforce HTTPS/TLS 1.2+ on all deployed traffic (Frontend ↔ Backend ↔ PostgreSQL SSL).
- **Encryption at Rest:** Leverage managed PostgreSQL encryption-at-rest (AES-256) in production; avoid storing unnecessary sensitive PII columns.
- **Backups & Recovery:** Enable automated daily snapshots + point-in-time recovery (PITR) on Managed PostgreSQL in Phase 10; document and test restore drills before real customer usage.
- **Audit Logging (`FR-046`):** Immutable append-only `audit_logs` capturing actor, org, action, resource, timestamp, and correlation ID. Application DB role has `INSERT`/`SELECT` only on `audit_logs`.
- **Segmentation Lifecycle Controls (Phase 8 Stage 2):**
  - Live 5-role model (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`) extended with 7 granular permissions: `segments:read`, `segments:create`, `segments:update`, `segments:refresh`, `segments:manage`, `segments:members:read`, `segments:members:manage` (`OWNER`/`ADMIN`: all 7; `ANALYST`: read/create/update/refresh/members:read; `VIEWER`: read/members:read; `SUPPORT_AGENT`: none).
  - Rule-based segment definitions use strict Pydantic AST validation (`extra="forbid"`, depth `<= 3`, predicates `<= 20`, 14 allowlisted fields, 11 operators) compiled strictly to named SQLAlchemy bind parameters (zero string interpolation or `eval()`/`exec()`).
  - `customer_segments` and `customer_segment_members` retain `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite tenant FKs, NULL-safe partial unique indexes, and `SELECT, INSERT, UPDATE` only (no `DELETE`) for `customer360_app`.
  - Synthetic/benchmark K-Means models are rejected from creating or refreshing production segments (`SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN`).
- **Support Ticket Controls (Phase 8 Stage 4):**
  - Eight granular RBAC permissions (`support_tickets:read/create/update/assign/resolve/close/read_events/import`); `OWNER`/`ADMIN` hold all 8, `SUPPORT_AGENT` lacks `import`, `ANALYST` holds `read` + `read_events`, `VIEWER` holds `read` only.
  - `support_tickets` and `support_ticket_events` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` and composite tenant FKs; `customer360_app` holds **no `DELETE`** on either table and **no `UPDATE`** on append-only `support_ticket_events`.
  - Cross-org/cross-customer linking on `interactions.support_ticket_id` is blocked by composite FK and canonical customer checks.
  - Audit logs and ticket event payloads omit raw ticket descriptions. See [PHASE_8_STAGE_4_RBAC_MATRIX.md](../phase-8/PHASE_8_STAGE_4_RBAC_MATRIX.md).
- **Customer Experience & Internal Note Controls (Phase 8 Stage 3):**
  - Twelve CX RBAC permissions (`interactions:*`, `interactions:read_internal`, `followups:*`, `feedback:*`); only `OWNER` and `ADMIN` hold `interactions:read_internal` by default (`ANALYST`, `SUPPORT_AGENT`, and `VIEWER` do not).
  - Visibility filtering (`visibility = 'workspace'`) is pushed down inside PostgreSQL queries **before** `COUNT(*)`, search, and pagination; unauthorized detail/patch returns `404` while write escalation returns `403`.
  - Follow-ups reject linking to unauthorized internal notes (`404`) and mask `interaction_id` to `null` for unauthorized callers.
  - CSV/XLSX interaction uploads force `visibility = 'workspace'` and reject `'internal_note'`.
  - `interactions`, `followups`, and `customer_feedback` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite tenant FKs, and `SELECT, INSERT, UPDATE` only (no `DELETE`) for `customer360_app`.
  - Audit logs omit raw `subject`, `description`, and `feedback_text`. See [PHASE_8_INTERNAL_NOTE_SECURITY.md](../phase-8/PHASE_8_INTERNAL_NOTE_SECURITY.md).
- **ML Monitoring Controls (Phase 7 Stage 7):**
  - `ml_monitoring_events` enforces `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite `(model_id, organization_id)` FK, and least-privilege `SELECT, INSERT, UPDATE` (no `DELETE`) for `customer360_app`.
  - Monitoring endpoints enforce `ml:read` (`ml:manage` for event status updates), bounded UTC windows (`<= 366` days), zero raw customer PII, and never auto-deactivate/retrain models.
- **Model Inference Controls (Phase 7 Stage 6):**
  - Production inference enforces all 10 eligibility invariants before cache lookup or `joblib.load`; `synthetic_test`, `benchmark`, inactive, failed, and retired models are never served.
  - Bounded in-process LRU cache keys include `(organization_id, model_id, version, artifact_checksum_sha256)` with explicit eviction on deactivation/retirement.
  - See [PHASE_7_INFERENCE_SECURITY.md](../phase-7/PHASE_7_INFERENCE_SECURITY.md).
- **ML Registry & Prediction Controls (Phase 7 Stage 5):**
  - RBAC permissions `ml:read`, `ml:train`, `ml:predict`, `ml:manage` mapped strictly to `OWNER`/`ADMIN` (all 4), `ANALYST` (`read`/`train`/`predict`), `VIEWER` (`read`), `SUPPORT_AGENT` (none).
  - All 4 ML tables (`ml_models`, `customer_predictions`, `customer_segments`, `customer_segment_members`) enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` with composite `(id, organization_id)` foreign keys.
  - `customer_predictions` is append-only: `customer360_app` holds `SELECT, INSERT` privileges only (no `UPDATE`/`DELETE`).
  - `synthetic_test` / `benchmark` models cannot be activated for production (enforced by both service policy and PostgreSQL `CHECK` constraint).
  - Model artifacts live outside PostgreSQL under private `ML_ARTIFACTS_DIR` (`<org_id>/<model_type>/<model_id>.joblib`), verified via SHA-256 checksum, byte size, symlink rejection, and path-containment checks; internal `artifact_key` paths are never exposed in API responses.

---

## 7. Data Retention, Deletion, Export & Privacy Considerations

- **Data Minimization:** Do not collect government IDs (Aadhaar/PAN/SSN), payment card PANs, or biometric data.
- **Retention:** Configurable `retention_days` on `organizations` (`FR-004`). Raw `ingestion_records` payloads should follow an agreed purge schedule after lineage verification.
- **Data Deletion / Anonymization (`FR-049`):** Replace PII columns (`full_name`, `primary_email`, `primary_phone`, `customer_identifiers.raw_value/normalized_value`) with deterministic anonymized tokens while preserving non-PII aggregate revenue records where legally permissible.
- **Data Export:** Support authorized org-admin export of a single customer's unified record in JSON (with audit trail).

### India SaaS Regulatory Review Note (Requires Legal Counsel)
If Customer 360 is ever deployed as a commercial SaaS serving Indian organizations or Indian residents, the following require **formal legal and compliance review** prior to launch (Phase 0 makes **no** claim of compliance):
1. **Digital Personal Data Protection Act, 2023 (DPDP Act)** and associated rules (Data Fiduciary vs. Data Processor obligations, notice/consent, Data Principal rights of access/correction/erasure, grievance redressal, breach notification).
2. **Information Technology Act, 2000 & IT (Reasonable Security Practices and Procedures and Sensitive Personal Data or Information) Rules, 2011** (where still applicable during transition).
3. **CERT-In Cybersecurity Directions (2022)** (incident reporting timelines and log retention obligations where applicable).
4. **Cross-border data transfer rules** if hosted outside India (e.g., Render / Vercel / Managed PostgreSQL regions).

---

## 8. Lightweight Threat Model (STRIDE Summary)

| Threat | Example Scenario | Mitigation |
|---|---|---|
| **Spoofing** | Forged JWT or stolen password | Argon2id hashing, strong signing key, short token TTL, refresh revocation |
| **Tampering** | Modified CSV formulas, altered org_id in request body | Server-derived `org_id`, schema validation, formula neutralization |
| **Repudiation** | Admin denies merging/anonymizing a customer | Immutable `audit_logs` + `customer_merge_history` |
| **Information Disclosure** | Org A queries Org B's customer UUID; secrets leaked in logs | Composite tenant FKs, mandatory `org_id` filters, RLS eval, log redaction, secret scan |
| **Denial of Service** | 500 MB CSV upload or login brute-force | Upload size/row caps, streaming/chunked parsing, auth rate limiting |
| **Elevation of Privilege** | `viewer` calls `/identity-reviews/{id}/resolve` | Central FastAPI RBAC dependency checks on every route |

---

## 9. Implementation Security Checklist (Phases 1–10)

- [ ] Argon2id password hashing verified with unit tests (no plaintext in DB/logs).
- [ ] JWT secret strength validated on startup; short TTL + refresh revocation active.
- [ ] RBAC guard tested with negative `401`/`403` tests on every protected endpoint group.
- [ ] Cross-tenant access tests pass across all repositories and API routers.
- [ ] PostgreSQL composite tenant foreign keys verified; RLS evaluated and documented.
- [ ] Strict CORS allowlist configured (no wildcard with credentials).
- [ ] Upload validation blocks `.exe`, `.xlsm`, oversized files, and path traversal filenames.
- [ ] CSV export formula-injection neutralization tested (if export added).
- [ ] Dependency vulnerability scan (`pip-audit` / `npm audit`) executed in Phase 9.
- [ ] No secrets or real PII committed to Git (verified continuously).
- [ ] Legal/DPDP review completed before any real personal data enters production.

## Phase 8 Stage 5 — Campaign Security & Least-Privilege Controls

- **Forced RLS & Composite FKs:** `campaigns`, `campaign_audience_members`, and `campaign_events` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` on `app.current_org_id` and composite `(..., organization_id)` foreign keys (including `(ingestion_batch_id, organization_id)` on `campaign_events`).
- **Append-Only Runtime Grants:** `customer360_app` holds `SELECT, INSERT, UPDATE` (no `DELETE`) on `campaigns` and `campaign_audience_members`, and **`SELECT, INSERT` ONLY** (no `UPDATE`, no `DELETE`) on `campaign_events`.
- **Granular 8-Permission RBAC:** See [PHASE_8_STAGE_5_RBAC_MATRIX.md](../phase-8/PHASE_8_STAGE_5_RBAC_MATRIX.md). `VIEWER` cannot read raw `campaign_events`, `/summary`, or `campaign_event` history rows (filtered in SQL before `COUNT(*)` and `LIMIT/OFFSET`). `dataset_type="campaign_events"` upload and retry enforce both `ingestion:upload`/`retry` and `campaigns:import`.
- **PII-Minimized Audits:** Audit entries record IDs, codes, transition metadata, and counters only — never raw descriptions or customer contact details.
