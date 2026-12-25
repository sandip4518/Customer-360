# Phase 6 — Data Quality & Reconciliation Rules

**Module:** `backend/app/analytics/queries/foundation.py` (`collect_data_quality_warnings`)

Every analytics response surfaces real, tenant-scoped reconciliation warnings alongside metric payloads whenever ambiguous or incomplete source records exist within the selected window.

## 1. Automated Reconciliation Warning Codes

| Code | Trigger Condition | Analytical Treatment |
|---|---|---|
| `PARTIAL_REFUND_WITHOUT_TX` | `orders.order_status = 'partially_refunded'` with 0 linked succeeded `refund`/`chargeback` rows | Order remains in `eligible_orders` at `orders.total_amount` (cannot invent refund amount); warning surfaced |
| `REFUND_EXCEEDS_ORDER_TOTAL` | Linked succeeded `refund + chargeback >= orders.total_amount` on `paid`/`fulfilled`/`partially_refunded` order | Excluded from `eligible_orders`, AOV, Repeat Purchase Rate, and cohort retention; cash flow retained in `reconciled_tx` |
| `UNLINKED_REFUND` | Succeeded `refund`/`chargeback` with `order_id IS NULL` | Applied to customer-level `net_revenue`, `historical_clv`, and `revenue_trends` only when the canonical customer has a succeeded same-currency payment with `occurred_at <= refund.occurred_at` |
| `UNLINKED_REFUND_NO_PRIOR_PAYMENT` | Unlinked `refund`/`chargeback` where canonical customer has no succeeded same-currency payment at or before the refund timestamp | Excluded from net deduction (`signed_amount = 0.00`) to avoid phantom negative revenue or attributing to future payments |
| `ADJUSTMENT_SIGN_AMBIGUOUS` | `transactions.transaction_type = 'adjustment'` | Excluded from all financial calculations because `amount >= 0` carries no debit/credit sign column |
| `ORDER_WITHOUT_PAYMENT_TX` | `orders.order_status IN ('paid','fulfilled')` with 0 linked succeeded `payment` transactions | Order included in order-based metrics; surfaced for financial reconciliation |
| `TRANSACTIONS_ON_MERGED_IDS` | `transactions.customer_id` points to a customer with `lifecycle_status = 'merged'` | Safely resolved to canonical surviving customer via `CANONICAL_CUSTOMER_CTE` |
| `UNRESOLVED_MERGE_CHAIN` | Canonical walk terminates at `lifecycle_status = 'merged'` (cycle, chain depth `> 10`, or missing/invalid target) | Excluded from per-customer identity attribution in `repeat_purchase_rate`, `cohort_retention`, and `rfm` (never attributed to an intermediate merged stub) |

## 2. Currency Separation

- Strict ISO 4217 grouping (`USD`, `INR`, `EUR`, etc.).
- Zero cross-currency summation and zero FX conversion.
- RFM scoring strictly evaluates a single currency (defaulting to `organizations.default_currency`).

## 3. Explicit Metric Availability States

- `available` — Computed from valid source records (including genuine `0` counts or `0.00%` rates).
- `insufficient_data` — Returned with `null` value when denominator is zero or no qualifying records exist (e.g., AOV with 0 eligible orders, CLV with 0 paying customers, churn with 0 prior buyers).
- `unavailable` — Deferred capabilities whose backing tables do not yet exist (`cx_activity` → Phase 8, `predictive_ml` → Phase 7, `campaign_attribution` → Phase 8).
