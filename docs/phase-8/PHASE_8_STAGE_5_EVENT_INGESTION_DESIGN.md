# Phase 8 Stage 5 — Campaign Events CSV/XLSX Ingestion Design

> **Status:** Implemented (awaiting formal engineering review — NOT yet accepted).

## 1. Contract Reuse (`data-engine`)

The loader reuses the pre-existing `data-engine/c360_data_engine/validation/schema_registry.py` contract for `dataset_type="campaign_events"` without changing shared schemas:

| Column | Type | Required | Constraints |
|---|---|---|---|
| `external_event_id` | `string` | YES | Source ID field, max length 120 |
| `external_campaign_id` | `string` | YES | Matches `campaigns.campaign_code` OR `(source_system_id, source_record_id)` within org |
| `external_customer_id` | `string` | YES | Source-scoped `customer_identifiers` (`identifier_type='external_id'`) |
| `event_type` | `enum` | YES | `sent`, `delivered`, `opened`, `clicked`, `converted`, `unsubscribed`, `bounced` |
| `occurred_at` | `datetime` | YES | Normalized to UTC |

## 2. Authorization & Private Storage

- `POST /api/v1/ingestion/upload` and `POST /api/v1/ingestion/batches/{id}/retry` enforce `campaigns:import` in addition to `ingestion:upload` / `ingestion:retry` when `dataset_type == "campaign_events"`.
- Files remain in private local storage via opaque UUID keys (never publicly exposed); `.exe`, `.xlsm`, oversized files, and malformed spreadsheets are rejected by the Phase 3 inspector.

## 3. Resolution, Deduplication & Conflict Detection

Executed per chunk inside `backend/app/services/ingestion/campaign_event_loader.py`:

1. **Bypassing pre-loader ID-only dedup:** Unlike entities whose `record_hash` is sufficient for silent deduplication across batches, `campaign_events` bypasses `seen_hashes` / `prior_loaded` shortcuts in `ingestion_service.py` so `load_campaign_event_records` authoritatively compares the full event payload against persisted `campaign_events` rows both within-file and across batches.
2. **Campaign resolution:** Matches strictly inside `organization_id` on `campaign_code == external_campaign_id` OR `(source_system_id == source_system_id AND source_record_id == external_campaign_id)`. Missing → `failed` (`CAMPAIGN_NOT_FOUND`); archived → `failed` (`CAMPAIGN_ARCHIVED`).
3. **Canonical customer resolution:** Strict source-scoped lookup in `customer_identifiers` (`identifier_type='external_id'`) followed by `CANONICAL_CUSTOMER_CTE`. Missing → `CUSTOMER_NOT_FOUND`; unresolved merge → `CUSTOMER_UNRESOLVED_MERGE`; archived → `CUSTOMER_ARCHIVED`.
4. **Duplicate vs Conflict policy on `(organization_id, source_system_id, external_event_id)`:**
   - Identical `(campaign_id, customer_id, event_type, occurred_at)` → `validation_status="duplicate"`, `error_code="DUPLICATE_EXTERNAL_EVENT"` (never re-inserted).
   - Any differing attribute → `validation_status="failed"`, `error_code="EVENT_ID_CONFLICT"` (never silently overwrites immutable append-only event history).
5. **Replayed files:** Phase 3 SHA-256 checksum and `Idempotency-Key` guarantees remain intact.
6. **Provenance:** Persisted rows record `source="ingestion_upload"`, `source_system_id`, `external_event_id`, `ingestion_batch_id`, and `metadata_json` containing `external_campaign_id`, `batch_id`, and `ingestion_record_id`.
7. **Quality summary:** Batch `quality_summary_json["campaign_event_ingestion"]` records `events_loaded`, `duplicates_skipped`, `conflicts_failed`, and `failed_rows`.
