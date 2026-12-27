# Phase 8 Stage 4 — Support Ticket Ingestion Design

## 1. Pipeline Integration

Support ticket imports reuse the existing Phase 3 `POST /api/v1/ingestion/upload` and `POST /api/v1/ingestion/batches/{batch_id}/retry` infrastructure with `dataset_type="support_tickets"`:

- Requires **both** `ingestion:upload` (or `ingestion:retry`) **and** `support_tickets:import` (`OWNER` and `ADMIN` only by default).
- Keeps `data-engine/c360_data_engine/validation/schema_registry.py` backward-compatible with zero breaking changes.
- Persists validated rows chunk-by-chunk via `backend/app/services/ingestion/support_ticket_loader.py`.

## 2. Contract Mapping (`data-engine` -> `support_tickets`)

| Imported Field | Mapping / Rule |
|---|---|
| `external_ticket_id` | Stored in `source_record_id`; unique per `(organization_id, source_system_id, source_record_id)` |
| `external_customer_id` | Strict source-scoped lookup in `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`; missing/unresolved/archived fails row cleanly |
| `subject` | Required (`>= 3` chars, max `255`) |
| `status` | `open` → `open`, `in_progress` → `in_progress`, `waiting` → `pending`, `pending` → `pending`, `resolved` → `resolved`, `closed` → `closed`; other values fail row (`INVALID_TICKET_STATUS`) |
| `priority` | `low` → `low`, `normal` → `medium`, `medium` → `medium`, `high` → `high`, `urgent` → `urgent`; defaults to `medium`; other values fail row (`INVALID_TICKET_PRIORITY`) |
| `channel` | Optional lowercase string (`<= 32` chars) |
| `opened_at` | Required UTC timestamp |
| `resolved_at` | Optional UTC timestamp; must be `>= opened_at`; **required** when `status == 'resolved'` (`MISSING_RESOLVED_AT`) |
| `closed_at` | For `status == 'closed'`, uses `resolved_at` when present (`closed_at_source: "resolved_at"`) or falls back explicitly to `opened_at` (`closed_at_source: "opened_at_fallback"`) in `provenance_json` |

## 3. Idempotency, Retry Safety & Provenance

- **File-level:** SHA-256 checksum and explicit `Idempotency-Key` prevent duplicate batch execution.
- **Row-level:** Partial unique index `uq_support_tickets_source_ext` plus pre-insert check skips already-loaded external ticket IDs as `duplicate` (`DUPLICATE_EXTERNAL_TICKET`).
- **Retry:** Previously `loaded` rows are preserved and never re-inserted during `retry_batch`.
- **Provenance & Events:** Every imported ticket stores `provenance_json.source = "ingestion_upload"`, `batch_id`, `ingestion_record_id`, `external_ticket_id`, `raw_status`, and `raw_priority`, and appends a `support_ticket_events` row with `event_type = "imported"` and `actor_user_id = principal.user_id`.
- **Tenant & Field Safety:** Imported files cannot set `organization_id`, `ticket_number`, `assigned_to_user_id`, or `version`.

## 4. Out-of-Scope Ingestion

Commerce loaders (`orders`, `order_items`, `transactions`) and `campaign_events` ingestion remain strictly out of scope for Stage 4.
