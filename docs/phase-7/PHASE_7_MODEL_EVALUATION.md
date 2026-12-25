# Phase 7 — Model Evaluation & Comparison Methodology (Stage 4)

**Modules:** `ml/customer360_ml/evaluation/{segmentation,classification,regression}.py`, `training/trainer.py`

## 1. Metrics by Model Family

| Model Type | Metrics Computed | Undefined / Edge-Case Rule |
|---|---|---|
| `kmeans_segmentation` | Inertia, cluster sizes, Silhouette score, Davies-Bouldin index, Calinski-Harabasz score | Returns `None` unless `2 <= n_clusters < n_samples` |
| `churn_classification` | Precision, Recall, F1, ROC-AUC, PR-AUC, Brier score, confusion matrix (`tn/fp/fn/tp`) | Returns `None` for ROC-AUC/PR-AUC if only one class is present |
| `purchase_propensity` | Precision, Recall, F1, ROC-AUC, PR-AUC, Brier score, confusion matrix (`tn/fp/fn/tp`) | Same as churn |
| `value_regression` | MAE, RMSE, Median AE, Mean residual, $R^2$ (single currency) | Returns `None` for $R^2$ if `n < 2` or zero target variance |

## 2. Model Selection Rule

- Compare `LogisticRegression` baseline vs `RandomForestClassifier` on the **exact same temporal validation split** via `select_best_by_validation_metric()`.
- Final holdout evaluations (`split_strategy="final_holdout"`) are **loudly rejected** by the selector so holdout data never influences model choice or hyperparameters.

## 3. Production Performance Notice

**Zero production evaluation metrics exist today.** All Stage 4 tests use explicitly tagged `DatasetProvenance.SYNTHETIC_TEST` fixtures strictly to validate code correctness and invariants.
