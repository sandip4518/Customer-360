# Phase 3 Implementation Plan

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** Phase 3 — Data Integration, File Ingestion, ETL Pipeline, and Data Quality  
**Baseline Commit:** `4f3c94b` (`feat(auth): implement organizations rbac and tenant security`)  
**Status:** Completed (Phase 3 verified; stopped prior to Phase 4)  
**Date:** 2026-12-23

---

## 1. Phase 2 Readiness Assessment

| Item | Verified State | Ready? |
|---|---|---|
| Git working tree | Clean at `4f3c94b` | YES |
| PostgreSQL 17 (Docker Compose) | `customer360-postgres` healthy on `0.0.0.0:5433->5432/tcp` | YES |
| Alembic revision (`dev` & `test`) | `0002_phase2_rls_and_security` (`18` tables + `alembic_version`) | YES |
| Existing ingestion tables | `source_systems`, `ingestion_batches`, `ingestion_records` present with composite tenant FKs & forced RLS | YES |
| Auth & tenant context | JWT `claims.org_id` + `resolve_org_principal` + `customer360_app` (`NOSUPERUSER, NOBYPASSRLS`) | YES |
| RBAC policy layer | Centralized `Permission` enum & `ROLE_PERMISSIONS` in `app/core/permissions.py` | YES |
| Audit logging | Append-only `record_audit_event()` with redaction | YES |

**Conclusion:** Phase 2 is fully ready. No blockers prevent Phase 3 implementation.

---

## 2. Reconciled Phase 0 vs. Phase 3 Discrepancies

| Topic | Phase 0 Baseline | Phase 3 Directive | Resolution |
|---|---|---|---|
| **API Paths** | `/api/v1/sources`, `/api/v1/imports/...` | `/api/v1/source-systems`, `/api/v1/ingestion/...` | Follow Phase 3 contract cleanly; document mapping in `PHASE_3_INGESTION_API.md` |
| **Dataset Types** | 6 types in `ingestion_batches` CHECK constraint | 7 candidate types (adds `CAMPAIGN_EVENTS`) | Add `campaign_events` to CHECK constraint in migration `0003` while NOT creating deferred Phase 8 tables |
| **Batch Status** | 6 statuses (no `cancelled`) | Adds `CANCELLED` | Add `'cancelled'` to `ingestion_batches.status` CHECK constraint in migration `0003` |
| **Pandas vs Streaming** | Baseline stack allows Pandas | Streaming/chunked reading; avoid unnecessary full-file memory load | Use Python stdlib `csv` + `openpyxl(read_only=True)` + `defusedxml` for bounded-memory chunked processing in `data-engine/` (zero heavy DataFrame copies for synchronous 10 MB / 50k row uploads) |
| **Active Org Context** | Path param on Phase 2 `/organizations/{id}` routes | No `org_id` in `/source-systems` or `/ingestion` paths | Derive strictly from verified JWT `claims.org_id` and re-verify active membership via `resolve_org_principal` — never trust uploaded file or form `organization_id` |

---

## 3. Relevant Requirement IDs

- **Functional:** `FR-014` (source systems), `FR-015` (CSV import), `FR-016` (XLSX import), `FR-017` (schema validation), `FR-018` (normalization), `FR-019` (duplicate detection & idempotency), `FR-020` (batch status tracking), `FR-021` (failed row reporting & retry), `FR-022` (data quality reporting), `FR-046` (audit logging).
- **Non-Functional:** `NFR-003` (local ingestion target — measured honestly, not assumed), `NFR-005` (modular boundaries), `NFR-006` (idempotent retries), `NFR-007` (bounded transactions), `NFR-010` (env config), `NFR-011` (tenant isolation/RLS), `NFR-012` (upload security), `NFR-014` (exact `Decimal` / UTC / ISO currency), `NFR-015` (structured logs + audit), `NFR-018` (tests).

---

## 4. Architecture & Package Boundary

- **`data-engine/` (`c360_data_engine`):** Reusable, framework-agnostic ETL library (no FastAPI, no SQLAlchemy, no auth):
  - `ingestion/file_inspector.py`: Extension, magic-byte/content, UTF-8/BOM, ZIP-bomb expansion guard, worksheet inspection, size & filename checks.
  - `ingestion/file_parser.py`: Streaming CSV & read-only XLSX chunk generators preserving 1-based source row numbers.
  - `validation/schema_registry.py`: Centralized contracts for all 7 dataset types (`customers`, `orders`, `order_items`, `transactions`, `support_tickets`, `interactions`, `campaign_events`) with explicit alias mapping.
  - `validation/validation_engine.py`: File-level & row-level validators supporting multiple errors per row.
  - `transformation/normalization.py`: Trimming, header normalization, email, UTC ISO timestamps, uppercase ISO 4217 currency, exact `Decimal`, country-hint-aware phone normalization.
  - `transformation/transformation.py`: Canonical normalized payload + deterministic SHA-256 `record_hash` (never merges customers).
  - `quality/summary.py`: Validation & quality summary builder separating file, row, transform, and persistence errors (no arbitrary weighted score).
- **`backend/app/services/ingestion/`:** Orchestration, RBAC, private local storage, idempotency, state transitions, bounded per-chunk DB commits, audit logging, retry, and cancel.

---

## 5. Proposed Limits (Configurable)

| Setting | Default |
|---|---:|
| `MAX_UPLOAD_SIZE_MB` | `10` MB |
| `MAX_UPLOAD_ROWS` | `50,000` rows |
| `INGESTION_CHUNK_SIZE` | `1,000` rows |
| `XLSX_MAX_UNCOMPRESSED_MB` | `100` MB (ZIP expansion ratio guard `<= 100x`) |
| `INGESTION_STORAGE_DIR` | `backend/var/uploads` (gitignored, outside any static route) |

---

## 6. Database Migration `0003_phase3_ingestion_enhancements`

Additive, reversible changes to existing approved tables only (no new tables):
- `ingestion_batches`: add `file_size_bytes BIGINT`, `storage_key VARCHAR(255)`, `idempotency_key VARCHAR(120)` + partial unique index `(organization_id, idempotency_key) WHERE idempotency_key IS NOT NULL`, `worksheet_name VARCHAR(120)`, `retry_count INTEGER NOT NULL DEFAULT 0`; extend `dataset_type` (`campaign_events`) and `status` (`cancelled`) CHECK constraints.
- `ingestion_records`: add `normalized_payload JSONB`, `errors_json JSONB NOT NULL DEFAULT '[]'::jsonb`.
- `roles`: update seeded `permissions_json` with Phase 3 permissions.

---

## 7. Security Controls & Idempotency

- **Upload safety:** Extension allowlist (`.csv`, `.xlsx`), magic-byte content check (PK zip header for XLSX, non-binary UTF-8 check for CSV), ZIP uncompressed size & ratio check + `defusedxml`, server-generated UUID storage keys, path traversal blocking, temp-file cleanup on failure.
- **Idempotency:** File SHA-256 checksum + optional explicit `Idempotency-Key` header per `(organization_id, source_system_id, dataset_type)`. Duplicate upload returns existing batch metadata (`is_duplicate_upload=true`) without re-inserting records. Intra-batch duplicate `record_hash` and cross-batch already-loaded `record_hash` (same org+source+dataset) are marked `duplicate`.
- **Concurrency:** Row-level `SELECT ... FOR UPDATE` on `ingestion_batches` during retry/cancel/processing transitions.
- **Partial failure:** Bounded chunk commits (`1,000` rows); invalid rows isolated and recorded with errors; batch marked `completed_with_errors` if any invalid/failed row exists (never falsely `completed`); DB error on a chunk rolls back that chunk and records `failed` or `completed_with_errors` with accurate reconciled counters.

---

## 8. Explicitly Excluded From Phase 3

Customer identity resolution, automatic merging, unified customer profiles, customer CRUD, orders/transactions business APIs, analytics/RFM, ML models, campaigns, support-ticket workflows, live third-party CRM API connectors, cloud object storage, frontend UI, async queues (Redis/Celery/Kafka), and production deployment.
