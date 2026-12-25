# Phase 7 — Model Implementations (Stage 4)

**Status:** Implemented & verified on `SYNTHETIC_TEST` fixtures only. **Production databases remain empty (`0` rows); zero production models have been trained or activated.**

## 1. Four Independent Model Families (`ml/customer360_ml/`)

| Model | Module | Algorithm(s) | Output |
|---|---|---|---|
| Customer Segmentation | `segmentation/kmeans.py` | `KMeans` (`n_init=10`, `StandardScaler`) | Neutral cluster labels (`cluster_N`) + measured centroid profiles |
| Churn Prediction | `churn/classifier.py` | `LogisticRegression` (baseline) & `RandomForestClassifier` (`class_weight="balanced"`) | Churn probability `[0, 1]`, risk band (`low`/`medium`/`high`) |
| Purchase Propensity | `propensity/classifier.py` | `LogisticRegression` (baseline) & `RandomForestClassifier` (`class_weight="balanced"`) | Purchase probability `[0, 1]` over horizon `H` |
| CLV Prediction | `clv/regressor.py` | `RandomForestRegressor` (`n_jobs=1`, single ISO currency) | Forecast future net spend inside `(T0, T0 + H]` |

## 2. Preprocessing & Safety

- `preprocessing/pipelines.py` keeps `SimpleImputer(strategy="median")` + optional `StandardScaler` strictly inside each fitted sklearn `Pipeline` (fit ONLY on training split).
- Rejects missing columns and `+/-inf`; asserts finite arrays before estimator fitting.
- All trainers set `is_active=False` and preserve `dataset_provenance`.
- Lean defaults tuned for local development hardware (Intel i3-1115G4, 8 GB RAM): `n_estimators=100`, `max_depth=8..10`, `n_jobs=1`.

## 3. Stage 5 Integration Path

Stage 5 will persist `ModelMetadataContract`, `EvaluationResultContract`, `ArtifactReference` (via `save_model_artifact` / `load_model_artifact` in `artifacts/serialization.py`), and append-only `PredictionBatchContract` rows inside RLS-enforced PostgreSQL tables (`ml_models`, `customer_predictions`, `customer_segments`, `customer_segment_members`).
