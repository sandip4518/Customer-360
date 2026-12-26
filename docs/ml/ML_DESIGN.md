# Machine Learning Design Specification

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.8.0-stage2 (Phase 7 Stages 1–7 Implemented; Phase 8 Stage 2 K-Means Snapshot Integration Live)  
**Target Phase:** **Phase 7 (Post-MVP)**  
**Primary Stack:** Scikit-learn, Pandas, NumPy, SQL, PostgreSQL

> **Integrity Notice:** No models have been trained and **zero accuracy, AUC, RMSE, or silhouette scores are claimed** in Phase 0. All models below are deferred designs to be implemented, evaluated, and versioned in Phase 7.

---

## 1. Cross-Cutting ML Principles

1. **Historical vs. Predictive Separation:** ML outputs are stored exclusively in `customer_predictions` (linked to `ml_models`), never overwriting observed analytics.
2. **Temporal Leakage Prevention:** Every supervised model uses a strict point-in-time **feature cutoff (`T_0`)**. Features use only events strictly `<= T_0`; target labels use only events in `(T_0, T_0 + H]`.
3. **Baseline First:** Always benchmark against a simple baseline (e.g., dummy/majority classifier, logistic regression, median value predictor) before evaluating more complex models.
4. **Reproducibility:** Fixed `random_state`, persisted feature schema version, training window timestamps, hyperparameter snapshots, and serialized Scikit-learn `Pipeline` artifacts.
5. **Explainability:** Store concise top feature contribution metadata (`explanation_json`) with every prediction where supported.

---

## 2. Planned Models

### 2.1 Customer Segmentation (`kmeans_segmentation`)
- **Business Problem:** Group customers with similar purchasing behaviors into interpretable behavioral segments for marketing and CRM strategy (`FR-038`).
- **Target Variable:** Unsupervised (no target label).
- **Feature Candidates (computed `<= T_0`):** Recency (days), Frequency (order count), Monetary (log1p net spend), AOV, average inter-purchase interval, refund rate, category diversity.
- **Preprocessing & Scaling:** `SimpleImputer` → `log1p` for skewed monetary/frequency features → `StandardScaler` inside an sklearn `Pipeline`.
- **Training Data:** Active/historical purchasing customers within a single `organization_id` and consistent primary currency (minimum recommended sample size checked before fitting).
- **Splitting / Validation:** Stability check across random seeds and temporal snapshot comparison (no train/test label leak).
- **Evaluation Metrics:** Silhouette Score, Davies–Bouldin Index, Calinski–Harabasz Score, cluster size balance, and business interpretability review.
- **Artifact Storage:** Cluster centroids + scaler stored in versioned `ml_models` entry; customer assignments written to `customer_segments` and `customer_segment_members`.

### 2.2 Churn Prediction (`churn_classification`)
- **Business Problem:** Estimate the probability that an existing customer will become inactive over the upcoming horizon window (`FR-039`).
- **Target Variable (Binary `y`):** `1` if the customer places **zero** qualifying orders in `(T_0, T_0 + H]` (where `H` matches the org's `churn_inactivity_days`, e.g., 90 days); `0` otherwise.
- **Feature Candidates (strictly `<= T_0`):** Recency, Frequency (30/90/180/365d), Monetary (30/90/180/365d), AOV trend, inter-purchase gap stats, refund count/ratio, tenure, support ticket count/recency (Phase 8), sentiment average (Phase 8).
- **Baseline & Candidate Algorithms:** `DummyClassifier` → `LogisticRegression` (regularized, class-weighted) → `RandomForestClassifier` / `HistGradientBoostingClassifier`.
- **Train/Test Splitting Strategy:** **Temporal split** (e.g., train on snapshot `T_0 - H`, validate on `T_0`, test on held-out later cutoff) — **never** naive random shuffling across time snapshots of the same customer (prevents customer/time leakage).
- **Leakage Prevention Checks:** Assert `max(feature_event_timestamp) <= T_0 < min(label_event_timestamp)`; fit scalers/imputers only on training fold; exclude `lifecycle_status = 'merged'` stubs and post-cutoff aggregations.
- **Evaluation Metrics:** ROC-AUC, PR-AUC (critical under class imbalance), Brier score (probability calibration), Precision/Recall/F1 at business-selected threshold, Lift@Top10%.
- **Prediction Storage:** Appended to `customer_predictions` with `prediction_type='churn_probability'`, `prediction_horizon_days=H`, `risk_band`, `model_id`, and `scored_at`.

### 2.3 Purchase Propensity Prediction (`purchase_propensity`)
- **Business Problem:** Score likelihood that a customer will place at least one qualifying order in the next `H` days (e.g., 30 or 60 days).
- **Target Variable (Binary `y`):** `1` if `>= 1` qualifying order occurs in `(T_0, T_0 + H]`, else `0`.
- **Feature Candidates:** Same leak-free behavioral & recency features as churn, plus days since last order vs. personal median cadence.
- **Splitting & Leakage Prevention:** Identical temporal cutoff discipline; include only customers observed before `T_0`.
- **Evaluation Metrics:** PR-AUC, ROC-AUC, Calibration / Brier Score, Lift@TopK%.

### 2.4 Customer Value Prediction (`value_regression`)
- **Business Problem:** Forecast expected net spend per customer over the next horizon window (e.g., 90 or 365 days), single currency per model.
- **Target Variable (Continuous `y`):** Net qualifying spend (payments minus refunds) inside `(T_0, T_0 + H]` in the org's primary currency.
- **Feature Candidates:** Historical LTV, trailing 30/90/180d spend, frequency, AOV, tenure, refund ratio.
- **Candidate Algorithms:** Median/trailing-mean baseline → `Ridge` regression → `HistGradientBoostingRegressor` (with `log1p(y)` or Tweedie/Poisson loss explored for zero-inflated spend).
- **Evaluation Metrics:** MAE, RMSE, $R^2$ (reported cautiously for skewed spend), and quantile/decile revenue calibration error.

---

## 3. Model Versioning, Storage & Monitoring

- **Registry (`ml_models`):** Stores `organization_id`, `model_type`, `version`, `algorithm`, `status` (`draft` → `evaluated` → `active` → `retired`), `training_window_start`, `training_window_end`, `hyperparameters_json`, `metrics_json`, and `artifact_uri`.
- **Promotion Gate:** Only models in `evaluated` status (with persisted holdout metrics) may be promoted to `active` (`FR-041`).
- **Prediction History (`customer_predictions`):** Strictly append-only (`scored_at` preserved) so historical predictions can be evaluated once real outcomes arrive.
- **Monitoring & Retraining:**
  - Track input feature distributions (missing rate spikes, mean/quantile shifts / PSI).
  - Track realized prediction performance (actual churn vs. predicted probability) once the horizon `H` elapses.
  - Trigger manual/scheduled retraining when data volume grows significantly, business cycles shift, or observed calibration degrades.
