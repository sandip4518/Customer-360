# Phase 7 — Outcome-Based Performance Monitoring

Performance monitoring evaluates stored predictions strictly against **matured actual outcomes** by reusing Stage 4 target generators (`build_churn_targets`, `build_propensity_targets`, `build_clv_targets`) and evaluation helpers (`evaluate_binary_classifier`, `evaluate_regressor`).

## Metrics Tracked
- **Churn & Purchase Propensity:** Precision, Recall, F1, ROC-AUC, PR-AUC, Brier Score, Confusion Matrix (`tn, fp, fn, tp`).
- **CLV (`value_regression`):** MAE, RMSE, Median Absolute Error, Mean Residual, R² (`None` when variance is zero or `n < 2`), strictly single ISO 4217 currency.

## Maturity, Leakage & Data Rules
- Requires `data_available_through >= cutoff + horizon_days` (`churn_inactivity_days` for churn). Incomplete follow-up returns `INSUFFICIENT_DATA` with `is_follow_up_complete=false`.
- Canonical customer resolution and refund/chargeback reconciliation mirror Stage 4/Phase 6 semantics identically.
- Minimum matured sample size default: `20`.
- Predictions alone are **never** used to compute accuracy or claim model quality.

## Degradation Thresholds (`v1.0.0` defaults)
- Binary `roc_auc` / `pr_auc` drop vs baseline: warning `>= 0.05`, critical `>= 0.10`.
- Binary `brier_score` increase vs baseline: warning `>= 0.05`, critical `>= 0.10`.
- Regression `mae` relative increase vs baseline: warning `>= 0.15`, critical `>= 0.30`.
