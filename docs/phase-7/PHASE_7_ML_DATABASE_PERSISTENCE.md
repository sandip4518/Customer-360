# Phase 7 — ML Database Persistence (Stage 5)

**Alembic Head:** `0006_phase7_ml_registry` (revises `0005_phase6_analytics_indexes`, fully reversible)

## 1. Tables Implemented (Reusing Phase 0 Approved Schema)

| Table | Purpose | Runtime Role Grants (`customer360_app`) | RLS |
|---|---|---|---|
| `ml_models` | Versioned model registry, hyperparameters, evaluation JSONB, lifecycle & artifact metadata | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` |
| `customer_predictions` | Append-only supervised prediction history (`churn_probability`, `purchase_propensity`, `predicted_clv`) | **`SELECT, INSERT` only** (append-only enforced in DB!) | `ENABLE` + `FORCE` |
| `customer_segments` | Neutral segmentation definitions (`cluster_0`, `cluster_1`, …) tied to a model snapshot | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` |
| `customer_segment_members` | Historical snapshot mapping customers to model-versioned segments | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` |

## 2. Key Database-Level Constraints

- **`ml_models`:**
  - `uq_ml_models_id_org (id, organization_id)` (supports composite tenant FKs)
  - `uq_ml_models_org_type_ver (organization_id, model_type, version)`
  - Partial unique index `uq_ml_models_active_org_type (organization_id, model_type) WHERE is_active = true`
  - `CHECK (is_active = FALSE OR (status = 'trained' AND dataset_provenance = 'production' AND activated_at IS NOT NULL))`
  - `CHECK (status <> 'retired' OR is_active = FALSE)`
  - `CHECK (model_type <> 'value_regression' OR currency_code IS NOT NULL)`
  - `CHECK (artifact_key IS NULL OR (artifact_checksum_sha256 IS NOT NULL AND artifact_size_bytes IS NOT NULL AND serializer IS NOT NULL))`
- **`customer_predictions`:**
  - Composite FKs `(customer_id, organization_id)` and `(model_id, organization_id)`
  - `CHECK (prediction_type IN ('churn_probability', 'purchase_propensity', 'predicted_clv'))` (segments rejected!)
  - `CHECK (prediction_probability IS NULL OR (prediction_probability >= 0.0 AND prediction_probability <= 1.0))`
  - `CHECK (prediction_horizon_days IS NULL OR prediction_horizon_days > 0)`
  - Partial unique idempotency index `uq_customer_predictions_org_idemp (organization_id, idempotency_key) WHERE idempotency_key IS NOT NULL`
- **`customer_segments` & `customer_segment_members`:**
  - `uq_customer_segments_org_model_key (organization_id, model_id, segment_key)`
  - `uq_segment_member_org_model_customer (organization_id, model_id, customer_id)` (allows customers to change segments across different model versions while preventing duplicates within one snapshot!)
