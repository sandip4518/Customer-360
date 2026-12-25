# Phase 6 — Analytics Architecture

**Status:** Implemented (Phase 6)  
**Baseline commit:** `1b84457`  
**Module:** `backend/app/analytics/` (modular monolith; no Kafka, Redis, Celery, or microservices)

## 1. Layer Breakdown

```text
React Frontend (lazy /analytics chunk)
  frontend/src/features/analytics/
    pages/AnalyticsPage.tsx          URL-synced filters, KPI cards, drill-down links
    charts/RevenueTrendChart.tsx     Zero-dependency accessible SVG + table
    charts/OrderVolumeChart.tsx      Zero-dependency accessible SVG
    charts/CohortHeatmap.tsx         Monthly UTC retention matrix
    charts/RfmSegmentChart.tsx       Interactive segment bars + rule display
    utils/format.ts                  ISO currency & percentage formatters
        │
        ▼ (Bearer JWT, server-derived org_id)
FastAPI Router (backend/app/analytics/api/router.py)
  Mounted at /api/v1/analytics
  Enforces get_active_org_principal + Permission.ANALYTICS_READ on every route
        │
        ▼
Analytics Service (backend/app/analytics/services/analytics_service.py)
  Parameterized SQLAlchemy text() queries (no dynamic SQL identifier interpolation)
  Centralized registry (metrics/registry.py) + deterministic RFM scorer (utils/rfm.py)
        │
        ▼
Shared SQL CTE Foundation (backend/app/analytics/queries/foundation.py)
  1. CANONICAL_CUSTOMER_CTE  — tenant-scoped, cycle-safe, bounded (depth < 10)
  2. PREAGG_ORDER_REFUNDS_CTE — pre-aggregates refunds+chargebacks by (org, order, currency)
  3. ELIGIBLE_ORDERS_CTE     — paid/fulfilled/partially_refunded with net_order_value > 0
  4. CUSTOMER_HAS_PAYMENT_CTE — verifies prior succeeded payment in same currency
  5. RECONCILED_TX_CTE       — signed cash-flow ledger excluding orphan unlinked refunds
        │
        ▼
PostgreSQL 17 (RLS ENABLE + FORCE on all tenant-owned tables)
```

## 2. Canonical Identity Resolution & Join-Multiplication Prevention

1. **Canonical Identity (`CANONICAL_CUSTOMER_CTE`):** Uses PostgreSQL 17 nested `WITH RECURSIVE walk AS (...)` starting from `customers WHERE organization_id = :org_id`. Tracks `visited UUID[]` (`NOT (p.id = ANY(w.visited))`) and bounds `depth < 10` so artificial merge cycles never loop infinitely.
2. **Pre-Aggregated Refunds (`PREAGG_ORDER_REFUNDS_CTE`):** Sums succeeded `refund` and `chargeback` transactions by `(organization_id, order_id, currency_code)` *before* joining to `orders`. An order with 2+ partial refunds joins to exactly 1 summary row, guaranteeing zero financial multiplication.
3. **Commerce Ingestion Loader Decision:** Explicitly **out of scope** for Phase 6. Production endpoints query real database tables exclusively; automated tests and benchmarks use isolated synthetic SQL fixtures in disposable `customer360_test`.
4. **Charting Strategy:** Implemented with zero-dependency, accessible, responsive SVG/HTML components inside the lazy-loaded `/analytics` chunk so no external charting dependency or security advisory is added.

## 3. Additive Database Indexes

Migration `0005_phase6_analytics_indexes` adds two purely additive, reversible composite indexes on `transactions` (zero column or constraint changes):
- `idx_tx_org_occurred_at` on `(organization_id, occurred_at)`
- `idx_tx_org_order_id` on `(organization_id, order_id) WHERE order_id IS NOT NULL`
