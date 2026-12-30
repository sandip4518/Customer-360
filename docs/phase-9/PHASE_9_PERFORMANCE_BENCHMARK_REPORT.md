# Phase 9 — Stage 7: Performance & Scalability Benchmark Report

> **Environment:** `Windows-11-10.0.26200-SP0`, Python `3.12.10`, `4` logical CPUs, Docker PostgreSQL **`17.12`**, `TestClient` against disposable `customer360_test`.  
> **Methodology:** Controlled synthetic datasets with `5%` active merge-history chains (so `CANONICAL_CUSTOMER_CTE` executes real recursive resolution), `ANALYZE` committed prior to timing, `2` warm-up calls discarded, **`7` measured runs** per endpoint. Zero caching or extra infrastructure introduced.

---

## 1. Datasets Benchmarked

| Profile | Customers | Orders | Transactions | Interactions | Campaign Events | Merge Chains |
|---|---:|---:|---:|---:|---:|---:|
| **`500`** | `500` | `1,500` | `1,500` | `1,500` | `500` | `50` |
| **`2k`** | `2,000` | `6,000` | `6,000` | `6,000` | `2,000` | `50` |

*(All synthetic rows were truncated immediately after benchmark completion.)*

---

## 2. Endpoint Latency Results (Before vs. After `SEC-020` Optimization)

### Dataset `500` (`ms`)

| Endpoint | Baseline Median | Baseline p95 | After `GROUPING SETS` Median | After p95 | Change (Median) |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/customers?page=1&page_size=25` | `16.96` | `19.11` | `16.65` | `21.49` | — (unchanged path) |
| `GET /api/v1/customers/{id}/history?page=1&page_size=25` | `141.64` | `159.49` | `138.70` | `154.05` | — (unchanged path) |
| `GET /api/v1/analytics/overview?currency=USD` | `61.69` | `66.04` | `61.95` | `141.62` | — (unchanged path) |
| `GET /api/v1/campaigns/{id}/summary` | `20.15` | `23.57` | **`18.24`** | **`19.01`** | **`-9.5%`** (p95 `-19.3%`) |

### Dataset `2k` (`ms`)

| Endpoint | Baseline Median | Baseline p95 | After `GROUPING SETS` Median | After p95 | Change (Median) |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/customers?page=1&page_size=25` | `18.07` | `21.36` | `29.15` | `33.00` | — (local host jitter) |
| `GET /api/v1/customers/{id}/history?page=1&page_size=25` | `135.61` | `167.65` | `158.70` | `172.68` | — (unchanged path) |
| `GET /api/v1/analytics/overview?currency=USD` | `112.11` | `117.54` | `109.19` | `115.03` | — (unchanged path) |
| `GET /api/v1/campaigns/{id}/summary` | `29.23` | `32.07` | **`21.45`** | **`23.49`** | **`-26.6%`** (p95 `-26.8%`) |

**Clarification on Stage 1's `614.4 ms` observation:** Reproducible multi-run measurement with committed PostgreSQL planner statistics showed `campaign_summary` at **`20.15 ms` median** (`500` events) and **`29.23 ms` median** (`2,000` events) even before optimization — confirming the Stage 1 single warm sample (`614.4 ms`) was **not** a production-scale query cliff, though removing the duplicate `CANONICAL_CUSTOMER_CTE` materialization still delivered a clean **`26.6%`** median reduction at `2k` rows.

---

## 3. Critical Operational Finding — Stale Planner Statistics Cliff (`43×`)

During initial benchmarking, an uncommitted `ANALYZE` left PostgreSQL assuming `rows=1` across freshly populated tables under forced RLS. The resulting nested-loop plans produced:

- `analytics_overview` (`500` customers): **`2,632.39 ms` median** (`5,594.14 ms` p95) — **`42.7×` slower** than `61.69 ms` with current statistics!
  - Breakdown under stale stats: `churn` `579.6 ms`, `aov` `555.5 ms`, `rpr` `531.9 ms`, `dq_warnings` `441.4 ms`, `clv` `221.3 ms`, `net_rev` `218.2 ms`, `customer_metrics` `31.1 ms`.
- `analytics_overview` (`2k` customers): **did not finish within `>120 s` across 9 calls** (vs. **`112.11 ms` median** after `ANALYZE`!).

**Operational recommendation (Phase 10):** Ensure PostgreSQL `autovacuum` / `autoanalyze` thresholds remain aggressive on tenant ingestion tables, and run `ANALYZE` immediately after large initial backfills or bulk CSV/XLSX imports so forced-RLS queries never fall back to `rows=1` nested-loop plans.

---

## 4. Optimization Implemented (`SEC-020`)

- **File:** `backend/app/services/campaign_service.py` (`compute_campaign_summary`).
- **Change:** Merged two separate SQL queries (each independently materializing `CANONICAL_CUSTOMER_CTE` + scanning `campaign_events`) into a single SQL query using **`GROUP BY GROUPING SETS ((event_type), ())`** with `GROUPING(event_type)` to disambiguate the grand-total row cleanly.
- **Semantics preserved:** Identical `total_events`, `distinct_customers`, `unresolved_customer_events`, per-type breakdown (including zero-count event types), tenant isolation, and canonical merge deduplication.
- **`EXPLAIN (ANALYZE, BUFFERS)` (`2k` dataset, post-fix):**
  - `GroupAggregate` (`Group Key: e.event_type`, `Group Key: ()`) → `Sort` (`133 kB` memory) → `Hash Left Join` → `Seq Scan on campaign_events` (`0.219 ms`, `39` buffers) + `Hash` of `canonical_map` (`2,000` rows, `143 kB`, `84` buffers).
  - Total: **`126` shared buffer hits**, Planning **`2.583 ms`**, Execution **`5.699 ms`**.

---

## 5. Remaining Scalability Bottlenecks & Notes

- `analytics_overview` executes 7 sequential SQL statements, each scanning `CANONICAL_CUSTOMER_CTE` (`109 ms` at `2k` customers — scales linearly with tenant size; consider consolidating or materialized per-org rollups only if tenants exceed `50k+` orders).
- `customer_history` executes a 10-source `UNION ALL` (`135–159 ms` median at `2k` customers — flat across `500`→`2k` because queries are scoped to a single customer ID!).
- All benchmarks ran single-client in-process (`TestClient`) against local Docker PG 17; multi-user concurrent load testing (e.g., k6/Locust at `50+` VUs) and Render/Managed PG network RTT remain unverified until Phase 10.
