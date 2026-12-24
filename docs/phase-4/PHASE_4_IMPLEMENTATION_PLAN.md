# Phase 4 Implementation Plan — Identity Resolution & Unified Customer Management

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** 4 (Identity Resolution & Unified Customer Management)  
**Baseline HEAD:** `d2f9cfe` (Phase 3 complete)  
**Alembic Baseline:** `0003_phase3_ingestion` → Target: `0004_phase4_identity`  
**Date:** 2026-12-24  
**Documentation Path Convention:** `docs/phase-4/PHASE_4_*.md` (matches `docs/phase-1/`, `docs/phase-2/`, and `docs/phase-3/` repository conventions).

---

## 1. Pre-Implementation Inspection Findings

- **Git state:** Branch `main`, HEAD `d2f9cfe` (`feat(ingestion): implement secure csv and xlsx etl pipeline`). Only `data-engine/c360_data_engine/py.typed` showed a trailing-newline diff.
- **Database state (PostgreSQL 17 Alpine via Docker Compose, port `5433`):**
  - Both `customer360` and `customer360_test` verified at Alembic revision `0003_phase3_ingestion`.
  - 19 tables present (`alembic_version` + 18 app tables), 15 tenant tables with `ENABLE` + `FORCE ROW LEVEL SECURITY`.
  - Restricted runtime role `customer360_app` verified: `rolsuper=False`, `rolbypassrls=False`, `rolcreatedb=False`, `rolcreaterole=False`.
  - 5 seeded system roles present: `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`.
- **Existing Identity & Customer Tables (from Phase 2 migration `0001_phase2_core_schema`):**
  - `customers`, `customer_identifiers`, `identity_match_reviews`, `customer_merge_history` already exist with composite tenant FKs `(id, organization_id)` and forced RLS.
  - Commerce/provenance tables present: `orders`, `order_items`, `transactions`, `source_systems`, `ingestion_batches`, `ingestion_records`, `audit_logs`.
  - Tables **not** yet created (deferred to later phases): `support_tickets`, `interactions`, `campaigns`, `campaign_events`, `customer_segments`, `customer_segment_members`, `ml_models`, `customer_predictions`. Profile endpoints expose **only** sections backed by existing tables.
- **Reusable ETL package:** `c360_data_engine` (`data-engine/`) provides `clean_string`, `normalize_email`, `normalize_phone`, and customer schema validation; Phase 4 reuses these normalizers directly with zero duplication.

---

## 2. Requirements & Traceability

| Requirement ID | Capability | Phase 4 Deliverable |
|---|---|---|
| `FR-009` | Unified customer creation & updates | `POST /customers`, `PATCH /customers/{id}` |
| `FR-010` | Tenant-scoped customer search | `GET /customers`, `GET /customers/search` |
| `FR-011` | Unified customer profile | `GET /customers/{id}` |
| `FR-012` | Customer identifiers & provenance | `GET /customers/{id}/identifiers`, `GET /customers/{id}/sources` |
| `FR-013` | Customer history timeline (existing tables) | `GET /customers/{id}/history` |
| `FR-023` | Deterministic matching | Priority 1 `external_id` → Priority 2 verified `email` → Priority 3 verified E.164 `phone` |
| `FR-024` | Email & phone normalization | Reuses `c360_data_engine` (no Gmail dot/plus stripping; no assumed country code) |
| `FR-025` | External ID mapping | `(organization_id, source_system_id, normalized_value)` case-preserving exact match |
| `FR-026` | Duplicate & conflict detection | Multi-candidate and cross-customer identifier conflict detection |
| `FR-027`–`FR-029` | Manual review queue | `GET /identity-reviews`, `GET /{id}`, `POST /approve`, `/reject`, `/request-information` |
| `FR-030` | Audited reversible merges | `POST /customers/{id}/merge`, `GET /{id}/merge-history`, `POST /customer-merges/{id}/reverse` |
| `FR-046` | Audit logging | Append-only audit events for creates, reviews, merges, reversals (no raw PII) |

---

## 3. Minimal Additive Schema Migration (`0004_phase4_identity`)

Revision ID `0004_phase4_identity` (20 chars, within `alembic_version.version_num VARCHAR(32)`). Fully reversible `downgrade()`.

| Table | Additive Change | Rationale |
|---|---|---|
| `customer_identifiers` | `verification_provenance VARCHAR(60)`, `verified_at TIMESTAMPTZ`, `ingestion_record_id UUID FK SET NULL`, partial index `idx_cust_ident_verified_lookup` | Verification provenance, staging lineage, fast P2/P3 deterministic lookups without cross-tenant unique conflicts |
| `identity_match_reviews` | `priority VARCHAR(20)`, `conflict_details_json JSONB`, `source_system_id UUID` (composite tenant FK), `candidate_customer_ids_json JSONB`; status CHECK reconciled to `pending`, `approved`, `rejected`, `needs_more_information`, `cancelled`; `review_type` extended; partial unique index `uq_match_reviews_pending_record`; index `idx_match_reviews_org_priority_status` | Phase 4 status contract, multi-candidate tracking, idempotent retry safety |
| `customer_merge_history` | `merge_strategy VARCHAR(40)`, `after_snapshot_json JSONB`, `reversal_reason TEXT`, lookup indexes on surviving & merged customers | Full conflict auditability and selective safe reversal |
| `customers` | Index `idx_customers_org_created (organization_id, created_at DESC)` | Stable search/listing sort & date-range filtering |
| `ingestion_batches` | `review_required_rows INTEGER NOT NULL DEFAULT 0` + non-neg check | Reconciles `total_rows = loaded + needs_review + duplicate + failed + skipped` accurately |
| `roles` | Update `permissions_json` for Phase 4 RBAC permissions | Keeps DB role catalog aligned with `app/core/permissions.py` |

No new tables are introduced; all existing forced RLS policies and least-privilege `customer360_app` grants remain intact.

---

## 4. Identity Resolution Priority & Non-Negotiable Rules

1. **Priority 1 — Exact `external_id`** within `(organization_id, source_system_id)`. Case-preserving trimmed match.
2. **Priority 2 — Verified normalized `email`** (trim + lowercase + syntax check; **no** Gmail dot/plus stripping). CSV imports are **never** marked verified automatically.
3. **Priority 3 — Verified unambiguous E.164 `phone`** (requires explicit `+` prefix or explicit known `country_code` hint; **never** assumes Indian `+91` by default). Incomplete or ambiguous numbers never match automatically.
4. **Priority 4 — Manual Review Queue** when:
   - Incoming `external_id` matches Customer A while another incoming identifier matches Customer B (conflict).
   - Multiple distinct surviving customers match verified email/phone.
   - An unverified (or ambiguous) email/phone matches an existing customer.
   - No P1–P3 match exists, but an active customer has the same normalized `full_name` (name-only match is **never** auto-merged).

**Hard prohibitions:** Never auto-merge on name, fuzzy name, address, DOB, or behavior. Never silently overwrite conflicting canonical fields. Never auto-merge two existing customers during ordinary ingestion.

---

## 5. RBAC Permission Additions

| Permission | `OWNER` | `ADMIN` | `ANALYST` | `SUPPORT_AGENT` | `VIEWER` |
|---|---|---|---|---|---|
| `customers:read` | YES | YES | YES | YES | YES |
| `customers:search` | YES | YES | YES | YES | YES |
| `customers:create` | YES | YES | NO | NO | NO |
| `customers:update` | YES | YES | NO | NO | NO |
| `identity_reviews:read` | YES | YES | YES | YES | NO |
| `identity_reviews:approve` | YES | YES | NO | NO | NO |
| `identity_reviews:reject` | YES | YES | NO | NO | NO |
| `customers:merge` | YES | YES | NO | NO | NO |
| `customers:merge_reverse` | YES | YES | NO | NO | NO |

---

## 6. Modular Architecture

`backend/app/services/identity_resolution/`
- `normalizers.py` — wraps `c360_data_engine` normalizers with strict verification & E.164 unambiguity metadata.
- `identifier_matcher.py` — tenant-scoped deterministic SQL lookups (P1/P2/P3 + unverified/name-only candidates, cycle-safe merged-root resolution).
- `conflict_detector.py` — identifies multi-candidate and cross-customer identifier conflicts.
- `match_evaluator.py` — pure decision evaluator producing explainable outcome (`MATCHED_EXISTING_CUSTOMER`, `NEW_CUSTOMER_CREATED`, `REVIEW_REQUIRED`, `REJECTED_INVALID_RECORD`).
- `resolution_service.py` — persists new customers, identifier provenance, review cases, and fills missing canonical attributes safely without overwriting.
- `review_service.py` — queue pagination, detail inspection, atomic approve/reject/request-information workflows.
- `merge_service.py` — deadlock-safe `FOR UPDATE` locking, deterministic field-conflict policy, non-destructive soft merge, selective safe reversal with ambiguity checks.
- `profile_service.py` — unified profile from existing tables only, paginated history/sources/identifiers, parameterized tenant-scoped search.

**Ingestion Hook (`backend/app/services/ingestion/ingestion_service.py`):**
- Only for `dataset_type == "customers"`.
- Runs after Phase 3 validation/normalization/staging inside chunk transactions.
- Sets `resolved_entity_type='customer'`, `resolved_entity_id`, and `validation_status='needs_review'` for ambiguous/conflicting records; updates `review_required_rows` and `quality_summary_json["identity_resolution"]`.
- Preserves idempotency on retry (`uq_match_reviews_pending_record` + skip already-loaded/reviewed rows).

---

## 7. API Surface (`/api/v1`)

- **Customers:** `GET /customers`, `GET /customers/search`, `POST /customers`, `GET /customers/{customer_id}`, `PATCH /customers/{customer_id}`, `GET /customers/{customer_id}/identifiers`, `GET /customers/{customer_id}/history`, `GET /customers/{customer_id}/sources`, `GET /customers/{customer_id}/merge-history`
- **Identity Reviews:** `GET /identity-reviews`, `GET /identity-reviews/{review_id}`, `POST /identity-reviews/{review_id}/approve`, `POST /identity-reviews/{review_id}/reject`, `POST /identity-reviews/{review_id}/request-information`
- **Customer Merges:** `POST /customers/{customer_id}/merge`, `POST /customer-merges/{merge_id}/reverse`

---

## 8. Explicitly Excluded From Phase 4

Analytics dashboards, CLV/RFM/churn calculations, ML models/predictions, campaigns, frontend UI screens, external CRM/API connectors, fuzzy ML matching, Kafka/Redis/Celery/Kubernetes/microservices, and GitHub push.
