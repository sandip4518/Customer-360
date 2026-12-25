# Phase 7 — Target & Label Definitions (Stage 4)

**Label Definition Version:** `v1.0.0` · **Module:** `ml/customer360_ml/training/targets.py`

## 1. Churn Prediction (`churn_classification`)

- **Relationship with `organizations.churn_inactivity_days`:** In `v1.0.0`, the prediction horizon `H` **equals** `organizations.churn_inactivity_days` (default `90` days), passed explicitly into `build_churn_targets()`. Thus, the model predicts whether an eligible prior buyer will experience a continuous inactivity streak covering the full org-configured threshold `(T0, T0 + churn_inactivity_days]`.
- **Exact Boundary Semantics:**
  - Observation cutoff: `T0` (orders with `ordered_at <= T0` belong to historical observation, NOT the future outcome window).
  - Future outcome window: `(T0, T0 + H]` (strictly after `T0`, **inclusive** of exact `T0 + H`; an order at exact `T0 + H` counts as retained, while an order at `T0 + H + 1s` falls outside the horizon and results in churned `y = 1`).
  - Complete follow-up requirement: `data_available_through >= T0 + H` (if `data_available_through < T0 + H`, all canonical customers are excluded with `incomplete_future_follow_up`).
- **Positive (`1`):** Eligible prior buyer (`>= 1` eligible order in observation window `[obs_start, T0]` and first purchase at least `min_observation_days` before `T0`) with **zero** eligible orders in `(T0, T0 + H]`.
- **Negative (`0`):** Eligible prior buyer with **`>= 1`** eligible order (`net_order_value > 0`) in `(T0, T0 + H]`.
- **Excluded:** `unresolved_merged_identity`, `no_eligible_observation_purchase`, `insufficient_observation_history` (`(T0 - first_purchase) < min_observation_days`), or `incomplete_future_follow_up` (`data_available_through < T0 + H`).
- **Distinction from Phase 6:** Phase 6 descriptive churn inspects past inactivity ending at `as_of`; Phase 7 predictive churn forecasts future inactivity over `(T0, T0 + H]`.

## 2. Purchase Propensity (`purchase_propensity`)

- **Eligible Population:** Canonical customers with `first_seen_at <= T0` and age `>= min_customer_age_days`.
- **Positive (`1`):** **`>= 1`** eligible order (`net_order_value > 0`) inside `(T0, T0 + H]`.
- **Negative (`0`):** Zero eligible orders inside `(T0, T0 + H]`.
- **Excluded:** Unresolved merged identities, customers acquired after `T0`, insufficient age, or incomplete follow-up (`data_available_through < T0 + H`).

## 3. CLV Prediction (`value_regression`)

- **Follow-Up Completeness Gate:** Requires `data_available_through >= T0 + H`. A zero future spend target (`0.00`) is **only** assigned when the entire horizon `(T0, T0 + H]` is observable; otherwise `is_follow_up_complete=False`, `targets={}`, and every customer is excluded with `incomplete_future_follow_up`.
- **Target (`y`):** Net eligible order value in `(T0, T0 + H]` in the dataset's **single ISO 4217 currency** (`0.00` when buyer places no eligible order in the fully observed horizon). Linked succeeded refunds and chargebacks inside `(T0, T0 + H]` reduce net spend (and exclude fully reversed orders); refunds/chargebacks after `T0 + H` do not leak into the horizon target.
- **Excluded:** Unresolved merged identities, customers without eligible observation purchase, incomplete follow-up (`data_available_through < T0 + H`).
- **Distinction from Phase 6:** Historical CLV measures past realized spend; Phase 7 CLV forecasts future spend inside `(T0, T0 + H]`.

## 4. Customer Segmentation (`kmeans_segmentation`)

- Unsupervised (no future target label). Eligible population = canonical purchasing customers in one currency as of `T0`.
