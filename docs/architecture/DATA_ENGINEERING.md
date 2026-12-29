# Data Engineering Design

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Primary Stack:** Python, Pandas, SQL, PostgreSQL

---

## 1. Pipeline Lifecycle

Every ingestion run follows a strict, auditable 7-stage lifecycle:

```text
Extract → Validate → Normalize → Transform → Match → Load → Monitor
```

| Stage | Responsibility | Key Outputs | Failure Behavior |
|---|---|---|---|
| **1. Extract** | Verify source system is active, validate file type/MIME/size, compute SHA-256 checksum, read CSV/XLSX safely in chunks | `ingestion_batches` row (`pending`/`validating`), raw rows staged in `ingestion_records.raw_payload` | Reject invalid/oversized/macro files immediately (`400`/`413`/`415`) |
| **2. Validate** | Check required header columns, row data types, ISO dates, currency codes, non-null rules | Row status `valid` or `failed` with `error_code` & `error_message` | Missing required headers fail batch early; bad rows isolated cleanly |
| **3. Normalize** | Trim whitespace, lowercase emails, E.164 phone parsing, UTC timestamps, uppercase ISO 4217 currency, exact `Decimal` money | Standardized staging DTOs (raw payload remains untouched) | Unparseable field flags row error; never silently coerces bad money to `0` |
| **4. Transform** | Compute `record_hash`, detect intra-batch duplicates, map source columns to canonical Customer 360 schema | Canonical customer / order / transaction records | Duplicate rows tagged `duplicate` with reason |
| **5. Match** | Execute deterministic identity resolution within `organization_id` (see Section 5) | `auto_link`, `manual_review`, or `new_customer` decision | Conflicts halt auto-merge and enter `identity_match_reviews` |
| **6. Load** | Upsert/insert atomically inside PostgreSQL transactions using business idempotency keys | Loaded `customers`, `customer_identifiers`, `orders`, `order_items`, `transactions` | Transaction rollback on unexpected DB error; retry-safe |
| **7. Monitor** | Compute batch status counters, processing duration, and 6-dimension data quality summary | Persisted `ingestion_batches.quality_summary_json` + audit log | Surface alerts/errors in monitoring endpoint (`FR-048`) |

---

## 2. Source Adapters & File Ingestion

MVP supports file-based adapters sharing one canonical contract:
- **CSV Adapter (`FR-015`):** UTF-8 (with BOM handling via `utf-8-sig`), comma delimiter (explicitly validated), chunked reader for memory safety (`chunksize=1000`).
- **Excel Adapter (`FR-016`):** `.xlsx` only via `openpyxl` (`read_only=True, data_only=True`); rejects `.xlsm` and legacy `.xls`.

### Canonical Ingestion Contracts (MVP)

| Dataset Type | Required Columns | Optional Columns | Idempotency Key |
|---|---|---|---|
| `customers` | `external_id` | `full_name`, `first_name`, `last_name`, `email`, `phone`, `country_code`, `city`, `created_at` | `(org_id, source_system_id, external_id)` |
| `orders` | `external_order_id`, `external_customer_id`, `order_status`, `currency_code`, `total_amount`, `ordered_at` | `subtotal_amount`, `discount_amount`, `tax_amount` | `(org_id, source_system_id, external_order_id)` |
| `transactions` | `external_transaction_id`, `external_customer_id`, `transaction_type`, `status`, `currency_code`, `amount`, `occurred_at` | `external_order_id` | `(org_id, source_system_id, external_transaction_id)` |

---

## 3. Data Normalization & Missing Value Policy

| Field | Normalization Rule | Missing Value Policy |
|---|---|---|
| `email` | Strip whitespace, lowercase, basic syntax validation | Allowed `NULL` if `external_id` or `phone` present; excluded from email matching |
| `phone` | Strip spaces/dashes/parens, normalize to E.164 with explicit country hint/org default | Allowed `NULL`; unparseable string flagged invalid (not silently dropped) |
| `full_name` | Collapse internal spaces, trim | Allowed `NULL`; never used alone for auto-merge |
| `timestamps` | Parse ISO 8601; require timezone or apply org default timezone; store UTC `TIMESTAMPTZ` | Missing required event timestamp (`ordered_at`, `occurred_at`) fails the row |
| `currency_code` | Trim, uppercase, verify 3-letter ISO 4217 | Default to org `default_currency` only if column omitted and explicitly configured; otherwise fail row |
| `money amounts` | Parse via `Decimal` (strip optional grouping commas, verify >= 0, quantize `0.01`) | Missing required `total_amount`/`amount` fails row; never default silently to `0.00` |

---

## 4. Duplicate Detection, Idempotency & Retries

Three layers guarantee **zero duplicate loads on retry** (`NFR-006`):
1. **File Checksum Guard:** Compute SHA-256 of uploaded file bytes. Re-uploading an identical completed file for the same `(organization_id, source_system_id)` returns `409 Conflict` / skipped duplicate notice.
2. **Intra-Batch Hash Guard:** Compute `record_hash` over normalized business fields; duplicate rows within the same file are marked `duplicate` rather than double-processed.
3. **Database Unique Constraints:** `orders`, `transactions`, and `external_id` entries in `customer_identifiers` enforce composite unique keys per `(organization_id, source_system_id, external_id)`. Retries update/skip idempotently without throwing duplicate inserts.

### Retry Strategy
- Transient errors (e.g., temporary DB lock): retry **only** rows with `validation_status IN ('pending', 'failed')` where error is retryable; never re-insert `loaded` rows.
- Permanent data errors (invalid email, negative order total): require corrected re-upload or source fix; preserve failed row history in `ingestion_records`.

---

## 5. Identity Resolution Rules Summary

Matching executes strictly within a single `organization_id`:
1. **Priority 1 — Exact `external_id` match** within the same `source_system_id` → deterministic link.
2. **Priority 2 — Verified normalized `email` match** → deterministic link if single customer matches.
3. **Priority 3 — Verified normalized `phone` match** → deterministic link only if unambiguous (single customer matches).
4. **Conflict Rule:** If incoming record matches Customer A on email and Customer B on phone → **halt auto-merge**, insert `conflict` item into `identity_match_reviews`.
5. **Name-Only Safety Rule:** Matching `full_name` (even exact) **never** auto-merges two records; creates a `name_similarity` review candidate instead.
6. **Reversible Merges:** Every merge writes `customer_merge_history` snapshot before reassigning records.

---

## 6. Data Lineage & Three-Tier Data Relationship

```text
Source Layer (raw)              Standardized Layer (staging)         Unified Layer (golden)
──────────────────              ────────────────────────────         ──────────────────────
CSV / XLSX upload ──► ingestion_batches + ingestion_records ──► customers + customer_identifiers
(file checksum)       (raw_payload JSONB + row_number)          orders + order_items + transactions
                                     │                                    ▲
                                     └────── resolved_entity_id ──────────┘
```

Original source rows remain preserved in `ingestion_records.raw_payload` until an approved organization retention policy (`FR-049`) purges them.

---

## 7. Data Quality Dimensions & Reporting Model

Every batch computes and stores metrics in `ingestion_batches.quality_summary_json`:

| Dimension | Definition | Formula / Check |
|---|---|---|
| **1. Completeness** | Proportion of required/key fields populated | `non_null_count / total_rows` per key field (`email`, `phone`, `external_id`, `full_name`) |
| **2. Accuracy** | Conformance to cross-field business rules | Check `subtotal - discount + tax == total_amount` (within rounding tolerance), `resolved_at >= opened_at` |
| **3. Consistency** | Uniformity across sources & formats | Consistent ISO currency codes, UTC timestamps, valid enum statuses |
| **4. Validity** | Syntactic/domain format correctness | Valid email regex, valid E.164 phone, non-negative monetary `NUMERIC` values |
| **5. Uniqueness** | Absence of duplicate records/identifiers | `1 - (duplicate_rows / total_rows)` and intra-org external ID uniqueness |
| **6. Timeliness** | Freshness and ingestion delay | `now() - max(source_event_timestamp)` and batch processing duration (`completed_at - started_at`) |

Example `quality_summary_json` shape:
```json
{
  "completeness": { "email": 0.94, "phone": 0.81, "full_name": 0.99 },
  "validity": { "valid_emails": 0.97, "valid_phones": 0.95, "valid_amounts": 1.0 },
  "uniqueness": { "duplicate_rate": 0.02, "duplicate_rows": 20 },
  "consistency": { "currency_errors": 0, "timestamp_errors": 1 },
  "accuracy": { "order_total_mismatches": 0 },
  "timeliness": { "processing_seconds": 1.42, "max_event_lag_hours": 18.5 }
}
```
*(Illustrative schema example only — not measured runtime data.)*

## Phase 8 Stage 3 — Interaction CSV/XLSX DB Loader (`dataset_type="interactions"`)

Validated rows from `POST /api/v1/ingestion/upload` with `dataset_type="interactions"` are loaded transactionally per chunk by `backend/app/services/ingestion/interaction_loader.py`:

- Explicit `interaction_type` allowlist maps `web_event` → `website_activity`, `app_event` → `app_activity`, `nps`/`csat`/`ces`/`survey`/`review` → `feedback` with linked `customer_feedback` row; `'internal_note'` is rejected as `INVALID_INTERACTION_TYPE`.
- Customer lookup uses strict source-scoped `customer_identifiers` (`identifier_type='external_id'`) plus `CANONICAL_CUSTOMER_CTE`; unresolved merged stubs and archived customers fail cleanly.
- Idempotency is enforced at file level (SHA-256 checksum / `Idempotency-Key`) and row level (`uq_interactions_source_ext` on `(organization_id, source_system_id, source_record_id)`).
- Uploaded rows are unconditionally stored with `visibility = 'workspace'`.

## Phase 8 Stage 4 — Support Ticket CSV/XLSX DB Loader (`dataset_type="support_tickets"`)

Validated rows from `POST /api/v1/ingestion/upload` with `dataset_type="support_tickets"` require both `ingestion:upload` and `support_tickets:import` (`OWNER`/`ADMIN`) and are persisted per chunk by `backend/app/services/ingestion/support_ticket_loader.py`:

- Maps `data-engine` enums explicitly (`waiting` → `pending`, `normal` → `medium`) and rejects unsupported values, `resolved_at < opened_at`, and `resolved` rows missing `resolved_at`.
- Resolves `external_customer_id` strictly via source-scoped `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`.
- Enforces file-level and row-level idempotency (`uq_support_tickets_source_ext`), preserves retry safety, records `closed_at_source` (`"resolved_at"` vs `"opened_at_fallback"`), and appends `event_type = "imported"` with batch provenance.

## Phase 8 Stage 5 — Campaign Events CSV/XLSX DB Loader (`dataset_type="campaign_events"`)

Validated rows from `POST /api/v1/ingestion/upload` with `dataset_type="campaign_events"` require both `ingestion:upload` and `campaigns:import` (`OWNER`/`ADMIN`) and are persisted per chunk by `backend/app/services/ingestion/campaign_event_loader.py`:

- Reuses the existing `data-engine` `campaign_events` contract (`external_event_id`, `external_campaign_id`, `external_customer_id`, `event_type`, `occurred_at`).
- Resolves `external_campaign_id` within `organization_id` by `campaign_code` or source-scoped `source_record_id`; resolves `external_customer_id` strictly via source-scoped `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`.
- Bypasses ID-only pre-loader dedup so `load_campaign_event_records` distinguishes identical replays (`DUPLICATE_EXTERNAL_EVENT`) from differing payloads (`EVENT_ID_CONFLICT`) both within-file and across batches, without ever overwriting append-only events.
- Stores `source="ingestion_upload"`, `ingestion_batch_id`, and `quality_summary_json["campaign_event_ingestion"]` metrics.
