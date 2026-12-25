# Phase 6 — Performance & Benchmark Report

**Environment:** Local Docker PostgreSQL 17 (`customer360_test`, host port `5433`), Windows 11, Python 3.12.10  
**Role:** Restricted `customer360_app` with `ENABLE` + `FORCE ROW LEVEL SECURITY`  
**Synthetic Dataset:** `2,000` customers (`1,800` canonical, `200` merged stubs including 50 two-hop chains), `10,000` orders (`USD` and `INR`), `11,500` transactions (payments, partial refunds, chargebacks, unlinked refunds). `ANALYZE` run prior to measurement.

## 1. Measured `EXPLAIN ANALYZE` Results

| Query | Planning Time | Execution Time | Total Wall Time | Scan Pattern |
|---|---:|---:|---:|---|
| AOV (`CANONICAL_CUSTOMER_CTE` recursive) | `3.780 ms` | `19.821 ms` | `33.48 ms` | Seq scan (`customers`, `orders`, `transactions`) |
| AOV (direct `customer_id`, no CTE) | `0.228 ms` | `11.110 ms` | `13.63 ms` | Seq scan (`orders`, `transactions`) |
| Revenue Trends (`reconciled_tx`) | `0.726 ms` | `22.492 ms` | `26.47 ms` | Seq scan (`customers`, `transactions`) |

## 2. Recursive CTE vs Direct Join Conclusion

- Overhead of `CANONICAL_CUSTOMER_CTE` on 2,000 customers (200 merged, 2-hop chains) and 10,000 orders is **`+8.71 ms`** (`19.82 ms` vs `11.11 ms`, `1.78×`).
- Total query execution remains **well under the 500 ms NFR target** (more than 20× headroom).
- Decision: Keep `CANONICAL_CUSTOMER_CTE` for defensive canonical identity resolution across all analytics queries; re-benchmark if customer tables exceed 100k+ rows per tenant.

## 3. Index Migration Added

Because sequential scans occurred only due to 100% single-tenant selectivity in the disposable test DB, migration `0005_phase6_analytics_indexes` adds two compact composite indexes for multi-tenant production selectivity:
- `idx_tx_org_occurred_at` on `transactions(organization_id, occurred_at)`
- `idx_tx_org_order_id` on `transactions(organization_id, order_id) WHERE order_id IS NOT NULL`

Verified reversible on `customer360_test` (`upgrade head` → `downgrade -1` → `upgrade head`), and applied to `customer360` (`0005_phase6_analytics_indexes (head)`).

## 4. Note on Local Benchmark Scope

These numbers reflect a single-tenant local Docker benchmark, not multi-region production concurrency or load testing.
