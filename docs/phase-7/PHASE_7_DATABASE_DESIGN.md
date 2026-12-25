# Phase 7 — ML Database Integration Design (Stage 2)

**Status:** Design only — **no migrations created in Stage 2** (scheduled for Stage 5)  
**Migration Dependency:** `down_revision = "0005_phase6_analytics_indexes"`  
**Runtime Role:** `customer360_app` (`ENABLE` + `FORCE ROW LEVEL SECURITY` required on every new table)

## 1. Minimum Required Persistence Model

Inspection of [DATABASE_DESIGN.md](../database/DATABASE_DESIGN.md) confirms the two originally planned ML tables (`ml_models`, `customer_predictions`) plus the two segment tables (`customer_segments`, `customer_segment_members`) are **sufficient** — no extra duplicate evaluation or training-job tables are needed in Phase 7.

| Table | Role | Why Reuse / Include |
|---|---|---|
| `ml_models` | Model registry, config snapshot, evaluation metrics, provenance, lifecycle | Already in Phase 0 ERD; extended with approved Stage 2 metadata columns |
| `customer_predictions` | Append-only prediction history per customer and model version | Already in Phase 0 ERD; extended with `model_version`, `confidence_score`, `feature_schema_version` |
| `customer_segments` | Named ML K-Means segment definitions (`segment_type = 'ml_kmeans'`) | Already in Phase 0 ERD; links cleanly to `ml_models` via definition metadata |
| `customer_segment_members` | Customer-to-segment assignments with distance/score JSON | Already in Phase 0 ERD; supports querying `/api/v1/ml/segments` |

*(Evaluation reports are stored directly in `ml_models.metrics_json` as serialized `EvaluationResultContract` JSONB — immutable once `status='trained'` — avoiding a redundant fifth table.)*

## 2. Key Schema Enhancements Over Phase 0 Draft

### `ml_models`
- **PK:** `id UUID DEFAULT gen_random_uuid()`
- **Tenant Ownership:** `organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT`
- **Constraints:**
  - `UNIQUE (id, organization_id)` (supports composite tenant FKs from child tables)
  - `UNIQUE (organization_id, model_type, version)`
  - **Partial unique index (active model rule):** `UNIQUE (organization_id, model_type) WHERE is_active = true`
  - `CHECK (model_type IN ('kmeans_segmentation','churn_classification','purchase_propensity','value_regression'))`
  - `CHECK (status IN ('not_started','insufficient_data','training','trained','failed','retired'))`
  - `CHECK (dataset_provenance IN ('production','synthetic_test','benchmark'))`
  - `CHECK (NOT is_active OR (status = 'trained' AND dataset_provenance = 'production'))`
  - `CHECK (currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$')`
- **Added Columns:** `is_active BOOLEAN NOT NULL DEFAULT false`, `feature_schema_version VARCHAR(32) NOT NULL`, `training_config_version VARCHAR(32) NOT NULL`, `dataset_reference VARCHAR(128) NOT NULL`, `dataset_provenance VARCHAR(24) NOT NULL`, `currency_code CHAR(3)`, `random_seed INTEGER NOT NULL`, `artifact_checksum_sha256 CHAR(64)`, `artifact_size_bytes BIGINT`, `trained_at TIMESTAMPTZ`, `error_metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb`, `created_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL`.
- **Indexes:** `(organization_id, model_type, created_at DESC)`, partial active index above.

### `customer_predictions`
- **PK:** `id UUID DEFAULT gen_random_uuid()`
- **Tenant Ownership:** `organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT`
- **Composite Tenant FKs:**
  - `(customer_id, organization_id) -> customers(id, organization_id) ON DELETE RESTRICT`
  - `(model_id, organization_id) -> ml_models(id, organization_id) ON DELETE RESTRICT`
- **Added Columns:** `model_version VARCHAR(40) NOT NULL`, `confidence_score NUMERIC(6,4)` (`CHECK BETWEEN 0 AND 1`), `feature_schema_version VARCHAR(32) NOT NULL`.
- **Indexes:** `(organization_id, customer_id, scored_at DESC)`, `(organization_id, model_id, scored_at DESC)`, `(organization_id, prediction_type, scored_at DESC)`.
- **Retention & Append-Only Rule:** Prediction rows are append-only (no destructive overwrite) so past scores can be audited against realized outcomes after horizon `H`. Legal anonymization of customer PII leaves numeric scores tied to the anonymized customer UUID.

## 3. RLS & Reversible Migration Rules

- Enable **both** `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` using `organization_id = current_setting('app.current_org_id', true)::uuid` (exact pattern from migrations `0002`–`0004`).
- Stage 5 migration must test `upgrade head → downgrade -1 → upgrade head` on disposable `customer360_test`.
