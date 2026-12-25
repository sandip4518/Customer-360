# Phase 7 — Typed Data Contracts (Stage 2)

**Package:** `ml/customer360_ml/contracts/`  
**Design choice:** Immutable Python stdlib `@dataclass(frozen=True, slots=True)` + `StrEnum` with explicit `__post_init__` invariants (zero FastAPI, Pydantic, or SQLAlchemy dependency inside `customer360_ml`).

## 1. Contract Inventory

| Module | Contracts | Key Invariants Enforced |
|---|---|---|
| `status.py` | `ModelType`, `PredictionType`, `ModelStatus`, `DataReadinessStatus`, `DatasetProvenance`, `LifecycleTransitionError` | Strict allowed transitions + production-only activation guard |
| `features.py` | `FeatureSpec`, `FeatureDatasetContract` | UTC timezone-aware windows; `observation_window_end <= observation_cutoff < target_window_start`; single ISO 4217 `currency_code` required when any monetary feature exists; no duplicate feature names; row/customer/target length equality |
| `training.py` | `TrainingConfigContract` | Non-negative `random_seed`; UTC windows; `target_horizon_days > 0` required for all supervised models; valid ISO currency |
| `evaluation.py` | `SegmentationMetrics`, `ClassificationMetrics`, `RegressionMetrics`, `EvaluationResultContract` | Strict model-type-to-metrics matching; nullable metric fields (`None` when undefined — never fabricated) |
| `models.py` | `ArtifactReference`, `ModelMetadataContract` | Relative traversal-free `storage_key`; 64-char lowercase hex SHA-256 checksum; `feature_schema_version` match across metadata, config, and evaluation; `is_active` requires `trained` + `production` provenance |
| `predictions.py` | `PredictionRecordContract`, `PredictionBatchContract` | `probability` bounded to `[0.0, 1.0]`; `currency_code` required for `predicted_clv`; batch `model_id`, `model_version`, and `feature_schema_version` consistency |

## 2. Four Distinct ML Problems

Each model type carries its own metrics container and prediction type:

| `ModelType` | `PredictionType` | `ModelMetrics` |
|---|---|---|
| `kmeans_segmentation` | `segment_assignment` | `SegmentationMetrics` (`cluster_count`, `inertia`, `cluster_sizes`, optional `silhouette_score`, `davies_bouldin_index`, `calinski_harabasz_score`) |
| `churn_classification` | `churn_probability` | `ClassificationMetrics` (`sample_count`, `positive_count`, `negative_count`, optional `precision`, `recall`, `f1`, `roc_auc`, `pr_auc`, `brier_score`, `confusion_matrix`) |
| `purchase_propensity` | `purchase_propensity` | `ClassificationMetrics` |
| `value_regression` | `predicted_clv` | `RegressionMetrics` (`sample_count`, `currency_code`, optional `mae`, `rmse`, `r2`, `mean_residual`) |

## 3. Provenance Separation

`DatasetProvenance` explicitly labels every dataset and model as `production`, `synthetic_test`, or `benchmark`. Only `production` models can ever pass `validate_activation_eligibility()`.
