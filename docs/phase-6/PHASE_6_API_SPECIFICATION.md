# Phase 6 — Analytics API Specification

**Base path:** `/api/v1/analytics`  
**Authentication:** Bearer JWT (`get_active_org_principal`)  
**Authorization:** `Permission.ANALYTICS_READ` (`analytics:read`) — granted to `OWNER`, `ADMIN`, `ANALYST`; denied (`403`) to `SUPPORT_AGENT`, `VIEWER`.  
**Tenant isolation:** Derived strictly from verified JWT `org_id` claim + transaction-local PostgreSQL RLS. Client-supplied `organization_id` query parameters are never trusted.

## Endpoints

| Method | Path | Purpose | Key Query Params |
|---|---|---|---|
| `GET` | `/analytics/definitions` | Canonical metric registry (formulas, rules, limitations) | — |
| `GET` | `/analytics/overview` | Combined KPIs, available currencies, warnings, unavailable capabilities | `start_at`, `end_at`, `currency`, `active_window_days`, `inactivity_days` |
| `GET` | `/analytics/customers` | Canonical customer population & commerce activity breakdown | `start_at`, `end_at`, `currency`, `active_window_days` |
| `GET` | `/analytics/revenue` | Per-currency revenue & eligible order trend series (omits empty buckets) | `granularity` (`day`/`week`/`month`), `start_at`, `end_at`, `currency` |
| `GET` | `/analytics/orders` | Alias exposing eligible order counts and AOV trends by period | `granularity`, `start_at`, `end_at`, `currency` |
| `GET` | `/analytics/aov` | Per-currency Average Order Value (`net_order_value > 0`) | `start_at`, `end_at`, `currency` |
| `GET` | `/analytics/clv` | Per-currency Historical Realized CLV (not predictive LTV) | `start_at`, `end_at`, `currency` |
| `GET` | `/analytics/repeat-purchase-rate` | Share of purchasing customers with ≥ 2 eligible orders | `start_at`, `end_at`, `currency` |
| `GET` | `/analytics/retention` | Monthly UTC cohort retention matrix (`is_partial` flag on current month) | `start_at`, `end_at`, `currency`, `max_months` (1–36) |
| `GET` | `/analytics/churn` | Descriptive inactivity churn (default `organizations.churn_inactivity_days`) | `as_of`, `inactivity_days`, `currency` |
| `GET` | `/analytics/rfm` | Paginated single-currency deterministic RFM customer table | `start_at`, `end_at`, `currency`, `segment`, `page`, `page_size` (≤ 100) |
| `GET` | `/analytics/rfm/segments` | Single-currency RFM segment distribution & rule descriptions | `start_at`, `end_at`, `currency` |

## Validation Rules

- `start_at > end_at` → HTTP `422 VALIDATION_ERROR`.
- `currency` not matching `^[A-Z]{3}$` → HTTP `422 VALIDATION_ERROR`.
- `granularity` outside `{day, week, month}` → HTTP `422 VALIDATION_ERROR`.
- `inactivity_days` outside `1..3650` → HTTP `422 VALIDATION_ERROR`.
- `page_size` capped at `100`.
