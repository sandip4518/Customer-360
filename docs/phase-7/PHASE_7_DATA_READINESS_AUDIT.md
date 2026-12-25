# Phase 7 — Data & ML Readiness Audit (Stage 1)

**Date:** 2026-12-25  
**Baseline Commit:** `f417b0f` (Phase 6 accepted closure on `main`; Phase 5 baseline `1b84457`, Phase 6 implementation `66869ff`)  
**Alembic Head:** `0005_phase6_analytics_indexes`  
**Audit Scope:** Read-only inspection of live PostgreSQL 17 databases, ORM/migrations, Phase 6 analytics foundation, RBAC permissions, Python environment, and frontend shell. **No ML implementation code or migrations were written in Stage 1.**

---

## 1. Live Database Audit (PostgreSQL 17)

Inspected via `MIGRATION_DATABASE_URL` (`customer360`) and `TEST_MIGRATION_DATABASE_URL` (`customer360_test`):

- **Alembic revision:** `0005_phase6_analytics_indexes` (identical in both databases).
- **Tables present (`19`):** `alembic_version`, `audit_logs`, `customer_identifiers`, `customer_merge_history`, `customers`, `identity_match_reviews`, `ingestion_batches`, `ingestion_records`, `order_items`, `orders`, `organization_invitations`, `organization_memberships`, `organizations`, `refresh_tokens`, `roles`, `source_systems`, `transactions`, `user_roles`, `users`.
- **Planned ML / CX tables NOT yet created (`0` exist):** `ml_models`, `customer_predictions`, `customer_segments`, `customer_segment_members`, `support_tickets`, `interactions`, `campaigns`, `campaign_events`.
- **RLS-enforced tables (`15`, all `relrowsecurity = true` AND `relforcerowsecurity = true`):** `audit_logs`, `customer_identifiers`, `customer_merge_history`, `customers`, `identity_match_reviews`, `ingestion_batches`, `ingestion_records`, `order_items`, `orders`, `organization_invitations`, `organization_memberships`, `organizations`, `source_systems`, `transactions`, `user_roles`.

### Row Counts & Historical Ranges

| Table | `customer360` (dev) | `customer360_test` (test) | Historical Time Range | Currencies |
|---|---:|---:|---|---|
| `organizations` | `0` | `0` | — | — |
| `users` | `0` | `0` | — | — |
| `customers` | `0` | `0` | — | — |
| `customer_identifiers` | `0` | `0` | — | — |
| `customer_merge_history` | `0` | `0` | — | — |
| `source_systems` | `0` | `0` | — | — |
| `ingestion_batches` | `0` | `0` | — | — |
| `ingestion_records` | `0` | `0` | — | — |
| `orders` | `0` | `0` | None | None |
| `order_items` | `0` | `0` | None | None |
| `transactions` | `0` | `0` | None | None |

> **Key Finding:** Both databases are clean with **zero** customer, order, or transaction records. Phase 6 test fixtures were isolated and truncated after testing. **Zero real training labels, historical cohorts, or production performance metrics exist today.**

---

## 2. Per-Model Readiness Assessment

| Model | Required Data | Available Data (Live DB) | Readiness |
|---|---|---|---|
| **Customer segmentation** (`kmeans_segmentation`) | Canonical purchasing customers with RFM & behavioural features in a single currency (orders + transactions; recommended `>= 20` customers for meaningful clusters) | `0` customers, `0` orders, `0` transactions | **blocked** (`insufficient_data` — pipeline/infra ready to build and verify on synthetic fixtures only) |
| **Churn prediction** (`churn_classification`) | Historical customers with `>= 2` temporal windows (feature cutoff `T_0` + label horizon `(T_0, T_0 + H]`, e.g., `>= 180` days of orders) and both churned & retained outcomes | `0` customers, `0` orders, `0` transactions, `0` labelled outcomes | **blocked** (`insufficient_data` — pipeline/infra ready to build and verify on synthetic fixtures only) |
| **Purchase propensity** (`purchase_propensity`) | Historical customers observed across `<= T_0` and outcome window `(T_0, T_0 + H]` with positive and negative repeat-purchase samples | `0` customers, `0` orders, `0` transactions, `0` labelled outcomes | **blocked** (`insufficient_data` — pipeline/infra ready to build and verify on synthetic fixtures only) |
| **CLV prediction** (`value_regression`) | Single-currency historical spend across observation window `<= T_0` and future target spend in `(T_0, T_0 + H]` with sufficient non-zero variance | `0` customers, `0` orders, `0` transactions, `0` historical value records | **blocked** (`insufficient_data` — pipeline/infra ready to build and verify on synthetic fixtures only) |

> **Integrity Decision:** No models may be reported as `trained` on production data, and **no production accuracy, AUC, PR-AUC, MAE, RMSE, $R^2$, or silhouette scores may be claimed**. Stages 2–9 will implement the full reusable, leak-free ML package, persistence, APIs, and UI while honestly returning `insufficient_data` whenever an organization lacks sufficient history. Isolated synthetic datasets will be used strictly for automated unit/integration tests and local benchmarking.

---

## 3. Reusable Foundation Already Present

### Phase 6 Analytics SQL Foundation (`backend/app/analytics/queries/foundation.py`)
- `CANONICAL_CUSTOMER_CTE` — tenant-scoped, cycle-safe, bounded (`depth < 10`), projects `is_unresolved_merge`.
- `PREAGG_ORDER_REFUNDS_CTE` — pre-aggregates succeeded `refund` + `chargeback` rows by `(organization_id, order_id, currency_code)`.
- `ELIGIBLE_ORDERS_CTE` — excludes `pending`, `cancelled`, `refunded`, and fully reversed orders.
- `CUSTOMER_HAS_PAYMENT_CTE` + `RECONCILED_TX_CTE` — exact `NUMERIC(14,2)` cash-flow reconciliation enforcing `first_payment_at <= t.occurred_at` for unlinked refunds.
- `organizations.default_currency` (`CHAR(3) NOT NULL DEFAULT 'USD'`, ISO `CHECK`) and `organizations.churn_inactivity_days` (`INTEGER NOT NULL DEFAULT 90`, `CHECK > 0`).
- **Missing for ML (Stage 3):** Point-in-time (`<= T_0`) versions of feature extraction and strict future target window `(T_0, T_0 + H]` builders so zero post-cutoff transactions or merges leak into features.

### Auth, RBAC & Multi-Tenancy (`backend/app/core/permissions.py`)
- Existing roles: `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`.
- Existing permissions include `analytics:read`, `customers:read`, `customers:search`, `audit:read`, etc.
- **No ML permissions exist yet** (`ml:read`, `ml:train`, `ml:predict`, `ml:manage` need to be added in Stage 7 and seeded consistently across roles).
- Recommended Phase 7 mapping (for user confirmation before Stage 7):
  - `OWNER`: `ml:read`, `ml:train`, `ml:predict`, `ml:manage`
  - `ADMIN`: `ml:read`, `ml:train`, `ml:predict`, `ml:manage`
  - `ANALYST`: `ml:read`, `ml:train`, `ml:predict` (no `ml:manage` activate/retire)
  - `SUPPORT_AGENT`: none (or read-only `ml:read` if customer churn risk display is desired)
  - `VIEWER`: `ml:read` (read-only segments/predictions, no train/predict/manage)

### Existing Planned Database Schema (`docs/database/DATABASE_DESIGN.md`)
Two ML tables (`ml_models`, `customer_predictions`) and two segment tables (`customer_segments`, `customer_segment_members`) are already designed in Phase 0. Note small gaps between the Phase 0 `ml_models` draft and the Phase 7 requirements to reconcile cleanly in Stage 5:
- Phase 0 `ml_models.status` uses `('draft','evaluated','active','retired')`; Phase 7 specifies `('not_started','insufficient_data','training','trained','failed','retired')` plus `active` promotion flag (or `is_active BOOLEAN` + `status` enum — cleanest additive design!).
- Additional `ml_models` columns needed in Stage 5: `feature_schema_version`, `dataset_reference`, `currency_code`, `random_seed`, `trained_at`, `error_metadata_json`, `created_by_user_id`.
- Additional `customer_predictions` columns needed: `model_version`, `confidence_score`, `feature_schema_version` (all tenant-scoped with composite FKs + `ENABLE`/`FORCE` RLS).
- **Important:** Do **not** store serialized model blobs inside PostgreSQL; store artifacts via a safe local artifact-storage abstraction outside public static directories (trusted app-generated files only).

### Python Environment (`backend/.venv`, Python 3.12.10)
| Package | Status |
|---|---|
| `fastapi` | `0.168.4` |
| `sqlalchemy` | `2.0.59` |
| `pydantic` | `2.14.4` |
| `numpy` | **NOT INSTALLED** |
| `pandas` | **NOT INSTALLED** |
| `scikit-learn` | **NOT INSTALLED** |
| `scipy` | **NOT INSTALLED** |
| `joblib` | **NOT INSTALLED** |
| `plotly` | **NOT INSTALLED** |

- **Dependency decision for Stage 2:** Install only the minimal required ML stack (`numpy`, `pandas`, `scikit-learn`, `joblib` — `scipy` comes transitively with `scikit-learn`) inside `ml/` (`pyproject.toml`) and `backend/.venv`. Do **not** install Plotly in Python since the React frontend already uses zero-dependency responsive SVG/HTML charts.

### Frontend (`frontend/`)
- React 19 + TypeScript 5.8 + Vite 6.4.6 + React Router 7 + TanStack Query 5.
- Lazy-loaded routes in `frontend/src/app/router.tsx` (`index.js` `380.03 kB` / `119.81 kB` gzip; `AnalyticsPage` `21.91 kB` / `5.79 kB` gzip).
- Sidebar navigation in `AppShell.tsx` ready for a permission-gated **Customer Intelligence** (`/intelligence`) entry in Stage 8.

### Unstaged Files Note
- `frontend/tsconfig.app.tsbuildinfo` remains modified from incremental TS builds and is intentionally left unstaged.

---

## 4. Risks & Recommendations Before Stage 2

1. **Zero real commerce data:** Because both DBs are empty and commerce CSV ingestion remains out of scope, Phase 7 will be fully engineered and test-validated on **isolated synthetic datasets**, while live API/UI states honestly display `insufficient_data` / `not_started` until real data is loaded.
2. **ML artifact security:** Never deserialize untrusted files. Use `joblib` strictly on server-generated paths inside a private `var/ml_artifacts/` directory, verified against SHA-256 digests stored in `ml_models`. Document single-instance local storage limitations.
3. **Model lifecycle alignment:** Confirm whether `ml_models` should keep `status` in `('not_started','insufficient_data','training','trained','failed','retired')` paired with `is_active BOOLEAN` (recommended so a trained model can be promoted/retired cleanly without colliding with training states).
4. **RBAC confirmation:** Confirm the recommended `ml:read` / `ml:train` / `ml:predict` / `ml:manage` mapping (including whether `SUPPORT_AGENT` should receive `ml:read`).

---

**Stage 1 Complete — Stopped for Review.** Awaiting approval before proceeding to **Stage 2 (ML Architecture & Data Contracts)**.
