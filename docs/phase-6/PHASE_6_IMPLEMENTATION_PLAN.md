# Phase 6 Implementation Plan — Customer Analytics & Business Intelligence

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** 6 (Stage 1 Complete — Awaiting User Approval for Stages 2–6)  
**Baseline Commit:** `1b84457` (Phase 5 complete & acceptance-verified)  
**Database Revision:** `0004_phase4_identity` (PostgreSQL 17, `customer360_app`, forced RLS on 15 tenant tables)  
**Date:** 2026-12-25

---

## 1. Stage 1 Data & Schema Audit Findings

### Existing Analytics-Relevant Tables (Live Schema Verified)

All 6 tables have `ENABLE` + `FORCE ROW LEVEL SECURITY` and exact `NUMERIC(14,2)` money + `CHAR(3)` ISO 4217 currency checks:

| Table | Dev Rows | Test Rows | Key Columns & Constraints Verified |
|---|---:|---:|---|
| `organizations` | 0 | 0 | `default_currency CHAR(3)`, `timezone VARCHAR(64)`, `churn_inactivity_days INT NOT NULL DEFAULT 90 (> 0)` |
| `customers` | 0 | 0 | `lifecycle_status IN ('active','inactive','merged','anonymized','archived')`, `merged_into_customer_id` (self-FK, no self-merge), `first_seen_at`, `last_activity_at` |
| `orders` | 0 | 0 | `order_status IN ('pending','paid','fulfilled','cancelled','refunded','partially_refunded')`, `currency_code`, `subtotal/discount/tax/total_amount >= 0`, `ordered_at`, `uq_orders_source_ext` |
| `order_items` | 0 | 0 | `order_id`, `sku`, `product_name`, `category`, `quantity > 0`, `currency_code`, `unit_price`, `line_total` |
| `transactions` | 0 | 0 | `order_id NULL`, `transaction_type IN ('payment','refund','chargeback','adjustment')`, `status IN ('succeeded','pending','failed')`, `currency_code`, `amount >= 0`, `occurred_at`, `uq_tx_source_ext` |
| `customer_merge_history` | 0 | 0 | `surviving_customer_id`, `merged_customer_id`, `is_reversed`, snapshots |

**Tables NOT present (deferred to Phase 7–8):** `support_tickets`, `interactions`, `campaigns`, `campaign_events`, `customer_segments`, `customer_segment_members`, `ml_models`, `customer_predictions`.  
**Existing RBAC Permission:** `analytics:read` already exists in `app/core/permissions.py` and is granted to `OWNER`, `ADMIN`, and `ANALYST` (denied to `SUPPORT_AGENT` and `VIEWER`).

---

## 2. Critical Data Limitations & Minimal Safe Solutions

| Limitation | Impact | Minimal Safe Solution (No Schema Rewrite) |
|---|---|---|
| **No `refunded_amount` column on `orders`** | Cannot compute net value of `partially_refunded` orders from `orders` alone | Join succeeded `refund` + `chargeback` rows in `transactions` by `order_id` + matching `currency_code`; emit `PARTIAL_REFUND_WITHOUT_TX` warning when missing |
| **`transactions.amount >= 0` with no sign for `adjustment`** | Cannot tell whether an `adjustment` is credit (+) or debit (−) | Exclude `adjustment` from net revenue; report count as data-quality warning (`ADJUSTMENT_SIGN_AMBIGUOUS`) |
| **No `returned` order status** | Returns cannot be distinguished from refunds | Document that returns map to `refunded`/`partially_refunded` |
| **No `support_tickets`/`interactions` tables yet** | Non-commerce engagement cannot be measured | Scope Active Customers & Churn strictly to qualifying orders / succeeded payments |
| **No commerce staging → entity loader yet** | Phase 3/4 stages `orders`/`order_items`/`transactions` into `ingestion_records` only; domain tables start empty | Query real `orders`/`transactions` tables directly (zero fake data); verify with isolated synthetic SQL fixtures in tests & benchmarks (optional loader requires explicit approval) |
| **No FX conversion table** | Multi-currency sums would be financially wrong | Group all monetary metrics strictly by ISO 4217 `currency_code`; zero FX conversion in Phase 6 |
| **Missing `transactions` indexes on `(org_id, occurred_at)` and `(org_id, order_id)`** | Potential seq-scan on large revenue trend & refund join queries | Measure with `EXPLAIN ANALYZE` in Stage 4; add only justified migration indexes if needed |

---

## 3. Metric Feasibility Classification

| Metric | Status | Authoritative Source | Key Dependency / Caveat |
|---|---|---|---|
| **Total Customers** | **READY** | `customers` | Excludes `merged` (and optionally `archived`); `anonymized` counted separately |
| **New Customers** | **READY** | `customers` | Uses `first_seen_at` within `[start, end]`; preserves older date on merges |
| **Active Customers** | **READY (Commerce-Only)** | `customers`, `orders`, `transactions` | Configurable window (default `90` days); qualifying orders/succeeded payments only |
| **Average Order Value (AOV)** | **READY (With Refund Join)** | `orders` + `transactions` | Excludes `pending`, `cancelled`, full `refunded`; subtracts linked succeeded refunds/chargebacks; grouped by `currency_code` |
| **Historical CLV** | **READY** | `customers`, `transactions` | Net realized `payment - refund - chargeback` per purchasing customer, grouped by `currency_code` (NOT predictive CLV) |
| **Repeat Purchase Rate** | **READY** | `orders` (canonicalized) | `>= 2` eligible orders / `>= 1` eligible order |
| **Cohort Retention Rate** | **READY** | `orders` (canonicalized) | Monthly cohorts by first eligible purchase; active = qualifying order in period `k` |
| **Descriptive Churn Rate** | **READY (Commerce Inactivity)** | `organizations`, `customers`, `orders` | Uses `organizations.churn_inactivity_days` (default `90`); excludes newly acquired cohort |
| **Revenue Trends (D/W/M)** | **READY** | `transactions` + `orders` | Net succeeded `payment - refund - chargeback`, grouped by `currency_code` |
| **RFM Segmentation** | **READY (Deterministic)** | `orders` + `transactions` | Per-currency `M` score; rank fallback when `< 5` distinct customers |
| **Support/Interaction Activity** | **BLOCKED (Phase 8)** | Missing tables | `support_tickets` & `interactions` do not exist yet |
| **Cross-Currency Consolidated Revenue** | **BLOCKED (No FX Table)** | Missing FX rates | Deferred; separate per-currency reporting only |
| **Adjustment-Adjusted Net Revenue** | **PARTIAL / WARNING** | `transactions` | `adjustment` excluded due to missing debit/credit sign |
| **Predictive CLV / Churn / K-Means** | **OUT OF SCOPE (Phase 7)** | — | Explicitly excluded from Phase 6 |

---

## 4. Planned Implementation Sequence (Stages 2–6 — Pending Approval)

- **Stage 2 — Analytics Data Foundation:** Canonical customer CTE, eligible order/transaction views/builders, currency-safe grouping helpers, data-quality warning collector (`backend/app/analytics/`).
- **Stage 3 — Analytics Engine:** Metric definition registry + reusable SQLAlchemy 2.x SQL aggregation services + independent golden-fixture unit tests.
- **Stage 4 — Analytics APIs:** `/api/v1/analytics/*` endpoints gated by `analytics:read` + forced RLS + `EXPLAIN ANALYZE` benchmark check (add minimal index migration only if justified).
- **Stage 5 — React Analytics Dashboard:** Lazy-loaded `/analytics` page with shared URL filters (date range, currency, granularity), KPI cards, charts, cohort heatmap, RFM segment table, data-quality warnings.
- **Stage 6 — Verification & Docs:** Full regression suites, browser E2E screenshots, remaining Phase 6 docs (`PHASE_6_ANALYTICS_ARCHITECTURE.md`, `PHASE_6_DATA_QUALITY.md`, `PHASE_6_API_SPECIFICATION.md`, `PHASE_6_SECURITY_REVIEW.md`, `PHASE_6_PERFORMANCE_REPORT.md`, `PHASE_6_TEST_REPORT.md`), local commit.
