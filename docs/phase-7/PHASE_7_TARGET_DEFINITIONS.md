# Phase 7 — Target & Label Definitions (Stage 4)

**Label Definition Version:** `v1.0.0` · **Module:** `ml/customer360_ml/training/targets.py`

## 1. Churn Prediction (`churn_classification`)

- **Configuration:** Uses `organizations.churn_inactivity_days` (`H`) explicitly passed into `build_churn_targets()`.
- **Positive (`1`):** Eligible prior buyer (`>= 1` eligible order in observation window `[obs_start, T0]`) with **zero** eligible orders in `(T0, T0 + H]`.
- **Negative (`0`):** Eligible prior buyer with **`>= 1`** eligible order in `(T0, T0 + H]`.
- **Excluded:** Unresolved merged identities, customers with no eligible observation purchase, insufficient observation history (`< min_observation_days`), or **incomplete future follow-up** (`data_available_through < T0 + H`).
- **Distinction from Phase 6:** Phase 6 descriptive churn inspects past inactivity; Phase 7 predictive churn predicts future inactivity over `(T0, T0 + H]`.

## 2. Purchase Propensity (`purchase_propensity`)

- **Eligible Population:** Canonical customers with `first_seen_at <= T0` and age `>= min_customer_age_days`.
- **Positive (`1`):** **`>= 1`** eligible order (`net_order_value > 0`) inside `(T0, T0 + H]`.
- **Negative (`0`):** Zero eligible orders inside `(T0, T0 + H]`.
- **Excluded:** Unresolved merged identities, customers acquired after `T0`, insufficient age, or incomplete follow-up (`data_available_through < T0 + H`).

## 3. CLV Prediction (`value_regression`)

- **Target (`y`):** Net eligible order value in `(T0, T0 + H]` in the dataset's **single ISO 4217 currency** (`0.00` when buyer places no order in horizon; Phase 6 refund/chargeback pre-aggregation applies).
- **Excluded:** Unresolved merged identities, customers without eligible observation purchase, incomplete follow-up (`data_available_through < T0 + H`).
- **Distinction from Phase 6:** Historical CLV measures past realized spend; Phase 7 CLV forecasts future spend inside `(T0, T0 + H]`.

## 4. Customer Segmentation (`kmeans_segmentation`)

- Unsupervised (no future target label). Eligible population = canonical purchasing customers in one currency as of `T0`.
