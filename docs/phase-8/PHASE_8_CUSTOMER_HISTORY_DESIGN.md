# Phase 8 Stage 3 — Unified Customer History Design

## 1. Objective

Replace the prior 100-row Python-merged prototype on `GET /api/v1/customers/{customer_id}/history` with a single SQL-backed, tenant-isolated, deterministically paginated `UNION ALL` timeline covering all operational Customer 360 events.

## 2. Canonical Identity Resolution

- Reuses `CANONICAL_CUSTOMER_CTE` from `app.analytics.queries.foundation` (no duplicated merge-traversal logic).
- Unresolved merged customer stubs are rejected cleanly or excluded from canonical timelines.
- When Customer B has been merged into surviving Customer A, queries for A include historical events attached to both A and B. Reversing the merge immediately restores independent event visibility without modifying interaction/feedback rows.

## 3. Event Sources (8 Unified Streams)

| `event_type` | Source Table | Authorization Gate | Notes |
|---|---|---|---|
| `ingestion_record` | `ingestion_records` | `customers:read` | Provenance rows linked to canonical customer |
| `order` | `orders` | `customers:read` | Order summary (amount + currency) |
| `transaction` | `transactions` | `customers:read` | Payment/refund/chargeback summary |
| `identity_review` | `identity_match_reviews` | `customers:read` | Pending/resolved match cases |
| `customer_merge` | `customer_merge_history` | `customers:read` | Merge & reversal audit events |
| `interaction` | `interactions` | `interactions:read` (`workspace`) + `interactions:read_internal` (`internal_note`) | Suppresses anchor rows already represented in `customer_feedback` |
| `followup` | `followups` | `followups:read` | Masks linked `interaction_id` if caller lacks `interactions:read_internal` |
| `feedback` | `customer_feedback` | `feedback:read` | Deduplicated against linked `interactions` anchor row |

## 4. Security Push-Down & Pagination

1. Authorization predicates (`visibility = 'workspace'`, `can_followups`, `can_feedback`) are applied **inside the SQL CTE BEFORE `COUNT(*)` and `LIMIT / OFFSET`**.
2. Unauthorized `internal_note` rows can never affect `total`, `total_pages`, or search hits.
3. Deterministic ordering uses:
   ```sql
   ORDER BY occurred_at DESC, event_type ASC, event_id ASC
   LIMIT :limit OFFSET :offset
   ```
4. Supports filters: `event_types` (comma-separated allowlist), `channel`, `date_from`, `date_to`, `page`, `page_size` (`<= 100`).
5. Eliminates the previous 100-row hard cap and avoids loading unbounded history rows into Python memory.

## 5. Deduplication Policy

When structured feedback (`customer_feedback`) references an anchor row via `interaction_id`, `customer_history_service` suppresses that `interactions` row using `NOT EXISTS (SELECT 1 FROM customer_feedback cf WHERE cf.organization_id = :org_id AND cf.interaction_id = i.id)`. Each feedback event therefore appears exactly once on the unified timeline.
