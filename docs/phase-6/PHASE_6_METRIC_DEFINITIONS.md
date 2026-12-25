# Phase 6 Metric Definition Registry (Approved & Clarified)

**Baseline:** `1b84457` (Schema `0004_phase4_identity`; `organizations.default_currency CHAR(3) NOT NULL DEFAULT 'USD'` verified live in PostgreSQL 17).  
**Commerce Ingestion Loader:** **OUT OF SCOPE** for Phase 6 — production analytics queries actual `orders`, `order_items`, `transactions`, `customers`, and `organizations` records only. Isolated synthetic SQL fixtures are used for tests and benchmarks.

---

## 1. Global Financial & Identity Guarantees

1. **Tenant Isolation:** Every query runs under `customer360_app` with PostgreSQL `FORCE ROW LEVEL SECURITY` AND explicit `organization_id = :org_id` filters.
2. **Pre-Aggregated Refund/Chargeback Joins (Zero Join Multiplication):**
   All `succeeded` `refund` and `chargeback` rows with `order_id IS NOT NULL` are **pre-aggregated by `(organization_id, order_id, currency_code)` in a dedicated CTE** *before* joining to `orders`. This enforces a strict `1:1` / `1:0` join and prevents duplicate deductions when an order has multiple partial refunds or chargebacks.
3. **Canonical Customer Resolution (Tenant-Scoped, Cycle-Safe, Bounded):**
   Recursive CTE starts from each tenant's `customers` rows and follows `merged_into_customer_id` strictly within `organization_id = :org_id`, tracking `path UUID[]` (`NOT (next_id = ANY(path))`) and stopping at `depth < 10`. Benchmarked against direct `customer_id` lookup in Stage 4.
4. **Currency Safety:** All monetary calculations group strictly by ISO 4217 `currency_code` (`^[A-Z]{3}$`). Zero cross-currency summation and zero FX conversion.
5. **Exact Arithmetic:** PostgreSQL `NUMERIC(14,2)` throughout (API serializes decimals as exact strings or Decimal-backed JSON — never binary float math in aggregation).
6. **Three Explicit Metric Availability States:**
   - `available`: Computed from valid source data (includes genuine `0` counts, e.g. `total_customers = 0`).
   - `insufficient_data`: Denominator is `0` or no qualifying records exist in the observation window (`value: null`, **never** disguised as `0.00`).
   - `unavailable`: Backing table/feature does not exist yet (e.g., support/interaction activity in Phase 8).

---

## 2. Transaction, Refund, Chargeback & Unlinked-Refund Rules

| Record / Scenario | Net Revenue & Historical CLV | Eligible Orders & AOV | RPR / Cohort Retention / RFM-F | Warning Code |
|---|---|---|---|---|
| **Succeeded `payment`** (`$100`) | `+$100.00` | Included (`$100.00`) | Qualifying purchase | — |
| **Partial `refund`** (`$30` on `$100` order) | `−$30.00` (net `+$70.00`) | Included at net `$70.00` (denom `+1`) | Still qualifying (`net > 0`) | — |
| **Full `refund`** (`order_status='refunded'`) | `−$100.00` (net `$0.00`) | **Excluded** from AOV num & denom | **Excluded** | — |
| **Linked `chargeback` (`< total`)** | `−amount` | Reduces `net_order_value` | Remains qualifying while `net > 0` | — |
| **Linked `chargeback` / `refund` (`>= total`) on non-`refunded` order** | `−amount` (exact net preserved) | **Excluded** from AOV num & denom (fully reversed) | **Excluded** | `REFUND_EXCEEDS_ORDER_TOTAL` |
| **`partially_refunded` order with 0 linked refund/chargeback tx** | Unchanged (tx table authoritative) | Included at `total_amount` with explicit warning | Qualifying | `PARTIAL_REFUND_WITHOUT_TX` |
| **Unlinked `refund` / `chargeback` (`order_id IS NULL`) — customer HAS succeeded payment in same currency** | Reduces customer Net Revenue & Historical CLV | Cannot adjust specific order | Unchanged | `UNLINKED_REFUND` |
| **Unlinked `refund` / `chargeback` (`order_id IS NULL`) — customer has NO succeeded payment in same currency** | **Excluded** from net deduction (unreconciled orphan) | Cannot adjust specific order | Unchanged | `UNLINKED_REFUND_NO_PRIOR_PAYMENT` |
| **`adjustment` transaction** | **Excluded** (`amount >= 0` has no sign) | Excluded | Excluded | `ADJUSTMENT_SIGN_AMBIGUOUS` |
| **`pending` / `failed` transaction** | Excluded | Excluded | Excluded | — |
| **`pending` / `cancelled` order** | Excluded | Excluded | Excluded | — |

---

## 3. Core Metric Definitions & Formulas

| Key | Name | Formula / Rule | Window | Zero-Data State |
|---|---|---|---|---|
| `total_customers` | Total Customers | `COUNT(DISTINCT canonical_id)` WHERE `lifecycle_status NOT IN ('merged','archived')` AND `first_seen_at <= as_of` | Point-in-time `as_of` | `available` (`0`) |
| `new_customers` | New Customers | `COUNT(DISTINCT canonical_id)` WHERE `first_seen_at ∈ [start, end]` AND `lifecycle_status NOT IN ('merged','archived')` | `[start, end]` | `available` (`0`) |
| `active_customers` | Active Customers | `COUNT(DISTINCT canonical_id)` with ≥ 1 eligible order OR succeeded `payment` in `[as_of - active_window_days, as_of]` | Configurable (default `90` days) | `available` (`0`) |
| `net_revenue` | Net Revenue | `SUM(payment - linked_refund - linked_chargeback - reconciled_unlinked_refund)` per `currency_code` | `[start, end]` | `insufficient_data` (`null`) when 0 succeeded tx |
| `aov` | Average Order Value | `SUM(net_order_value) / NULLIF(COUNT(eligible_orders), 0)` per `currency_code` | `[start, end]` | `insufficient_data` (`null`) |
| `historical_clv` | Historical CLV (Realized) | `SUM(net_realized_revenue) / NULLIF(COUNT(DISTINCT purchasing_customers), 0)` per `currency_code` (**NOT predictive CLV**) | Full history `<= as_of` | `insufficient_data` (`null`) |
| `repeat_purchase_rate` | Repeat Purchase Rate | `(COUNT(customers with ≥ 2 eligible orders) / NULLIF(COUNT(customers with ≥ 1 eligible order), 0)) × 100` | `[start, end]` | `insufficient_data` (`null`) |
| `cohort_retention` | Cohort Retention (Monthly) | `(COUNT(cohort customers with ≥ 1 eligible order in month k) / NULLIF(initial_cohort_size, 0)) × 100`; current month marked `is_partial: true` | Monthly UTC cohorts | `insufficient_data` when 0 cohorts |
| `descriptive_churn` | Descriptive Churn Rate | `(COUNT(customers with ≥ 1 eligible order before cutoff AND NO eligible order in (cutoff, as_of]) / NULLIF(COUNT(customers with ≥ 1 eligible order before cutoff), 0)) × 100` where `cutoff = as_of - threshold` | `threshold = org.churn_inactivity_days` (default `90`) | `insufficient_data` (`null`) |
| `revenue_trends` | Revenue Trends (D/W/M) | Bucketed `net_revenue`, `order_count`, `aov` per `currency_code` (`date_trunc('day'\|'week'\|'month', ...)`) | `[start, end]` | `insufficient_data` (`[]`) |
| `rfm_segmentation` | RFM Segmentation | Deterministic 1–5 scoring strictly per `currency_code` | Configurable (default `365` days) | `insufficient_data` (`[]`) |

---

## 4. RFM Scoring, Tie Handling & Small-Dataset Fallback Rules

Strictly computed **per single `currency_code`** (never comparing USD spend against INR spend). Only canonical customers with `>= 1` eligible order (with `net_order_value > 0`) in `[as_of - window_days, as_of]` are scored.

- **Raw Metrics:**
  - `recency_days`: `FLOOR(EXTRACT(EPOCH FROM (as_of - MAX(ordered_at))) / 86400)` (lower is better → inverted score).
  - `frequency`: `COUNT(DISTINCT eligible_order_id)` (higher is better).
  - `monetary`: `SUM(net_order_value)` in selected `currency_code` (higher is better).
- **Primary Method (`distinct_values >= 5`):** Deterministic percentile rank across tied values (`PERCENT_RANK()` on value so identical values **always receive the exact same score**, never arbitrarily split across buckets!):
  - Higher-is-better (`F`, `M`): `pct = rank_le / (n - 1)` → `1` if `< 0.2`, `2` if `< 0.4`, `3` if `< 0.6`, `4` if `< 0.8`, else `5`.
  - Lower-is-better (`R`): invert `pct` → lowest `recency_days` receives `5`.
- **Small-Dataset Fallback (`distinct_values < 5`):**
  - If **all values are tied** (`min == max`) → assign neutral midpoint score **`3`**.
  - Otherwise linear min-max scaling: `1 + round(4 * (value - min) / (max - min))` (inverted for `R`), clamped to `[1..5]`.
  - Response metadata explicitly exposes `scoring_method: "percentile_tied" | "small_dataset_minmax_fallback"`.
- **Segment Label Priority Order:**
  1. `Champions`: `R >= 4 AND F >= 4 AND M >= 4`
  2. `Loyal Customers`: `F >= 4 AND R >= 3`
  3. `New Customers`: `R >= 4 AND F == 1`
  4. `Potential Loyalists`: `R >= 3 AND F >= 2`
  5. `At Risk`: `R <= 2 AND F >= 3`
  6. `Hibernating`: `R <= 2 AND F <= 2`
  7. `Needs Attention`: All remaining purchasing customers
