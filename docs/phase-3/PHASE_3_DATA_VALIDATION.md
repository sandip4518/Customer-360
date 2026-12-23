# Phase 3 Data Validation & Fixture Catalog

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Source of Truth:** `data-engine/c360_data_engine/validation/schema_registry.py`

---

## 1. Supported Dataset Contracts

| Dataset Type | Source ID Key | Required Columns | Explicit Aliases (Only) |
|---|---|---|---|
| `customers` | `external_id` | `external_id` | `customer_id → external_id`, `email_address → email`, `phone_number → phone` |
| `orders` | `external_order_id` | `external_order_id`, `external_customer_id`, `order_status`, `currency_code`, `total_amount`, `ordered_at` | `currency → currency_code`, `order_id → external_order_id` |
| `order_items` | `external_order_item_id` | `external_order_item_id`, `external_order_id`, `product_name`, `quantity`, `currency_code`, `unit_price`, `line_total` | *(none)* |
| `transactions` | `external_transaction_id` | `external_transaction_id`, `external_customer_id`, `transaction_type`, `status`, `currency_code`, `amount`, `occurred_at` | *(none)* |
| `support_tickets` | `external_ticket_id` | `external_ticket_id`, `external_customer_id`, `subject`, `status`, `opened_at` | *(none)* |
| `interactions` | `external_interaction_id` | `external_interaction_id`, `external_customer_id`, `interaction_type`, `occurred_at` | *(none)* |
| `campaign_events` | `external_event_id` | `external_event_id`, `external_campaign_id`, `external_customer_id`, `event_type`, `occurred_at` | *(none)* |

*Unexpected columns (including a spoofed `organization_id` column) are recorded inside `quality_summary.unexpected_columns` and never override server-derived tenant ownership.*

---

## 2. Normalization Rules

- **Headers:** Trim, lowercase, collapse whitespace/hyphens to underscores. Reject empty or duplicate normalized headers.
- **Strings:** Trim surrounding whitespace; empty strings normalize to `None`.
- **Emails:** Trim, lowercase, RFC-compatible basic syntax check (`<= 255` chars, reject `..`).
- **Phones:** Strip non-digits; require 7–15 digits. Prefix `+` preserved; known `country_code` hint (`US`, `CA`, `IN`, `GB`, `AU`, `DE`, `SG`) converts to E.164; unknown country preserves digits without guessing.
- **Currency:** Trim, uppercase, enforce `^[A-Z]{3}$`.
- **Decimals:** Exact `Decimal` (never `float`), `ROUND_HALF_UP` to `0.01`, reject `NaN`/`Inf` and negatives when prohibited.
- **Integers:** Reject fractional values (e.g., `2.5`); accept Excel-style `2.0`.
- **Timestamps:** Parse ISO 8601 (incl. `Z`) plus `%Y-%m-%d`, `%Y-%m-%d %H:%M:%S`, `%d-%m-%Y`, `%Y/%m/%d`; emit UTC-aware ISO 8601.

---

## 3. Record Validation Statuses

| Status | Meaning |
|---|---|
| `loaded` | Valid, normalized, transformed, and persisted cleanly (staging layer; not merged into `customers` until Phase 4) |
| `failed` | One or more field/format/column errors (`errors_json` holds all errors for the row) |
| `duplicate` | Duplicate `record_hash` within the same file (`DUPLICATE_IN_FILE`) or prior loaded batch for the same org+source+dataset (`DUPLICATE_PREVIOUS_BATCH`) |
| `skipped` | Reserved for explicitly skipped rows |

---

## 4. Synthetic Test Fixtures (`data-engine/tests/fixtures/`)

Generated programmatically by `data-engine/scripts/generate_fixtures.py` (zero real PII):

| Fixture | Format | Expected Outcome |
|---|---|---|
| `customers_valid.csv` | CSV (UTF-8 BOM) | `completed` (3 loaded, 0 failed) |
| `customers_invalid.csv` | CSV | `completed_with_errors` (1 loaded, 3 failed; row 3 has multi-error array; `unexpected_col` flagged) |
| `customers_duplicates.csv` | CSV | `completed` (2 loaded, 1 `DUPLICATE_IN_FILE`) |
| `customers_missing_columns.csv` | CSV | `failed` (`MISSING_REQUIRED_COLUMN: external_id`) |
| `customers_large.csv` | CSV (5,000 rows) | `completed` (5,000 loaded) |
| `orders_valid.csv` | CSV | `completed` (2 loaded) |
| `transactions_valid.csv` | CSV | `completed` (2 loaded) |
| `support_tickets_valid.csv` | CSV | `completed` (2 loaded) |
| `mixed_quality.xlsx` | XLSX (2 sheets) | Without `worksheet_name`: `400 MULTIPLE_WORKSHEETS`; with `customers_mixed`: `completed_with_errors` (1 loaded, 1 failed, 1 dup) |
| `malformed_file.csv` | CSV | Malformed quotes for parser resilience testing |
