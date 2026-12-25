# Phase 7 — Drift Detection Methodology & Thresholds

**Threshold Version:** `v1.0.0` (defaults; configurable via `MonitoringThresholds`, explicitly tagged `default` vs `configured`).

## Numerical Features (PSI & Pure-NumPy Two-Sample KS)
- **Population Stability Index (PSI):** Reference quantile-based bins (`n_bins=10`, `-inf`/`+inf` outer edges, smoothing `eps=1e-4`). Standard heuristic defaults: warning `>= 0.10`, critical `>= 0.25`.
- **Kolmogorov-Smirnov Statistic (`D`):** Exact pure-NumPy two-sample supremum `max |F_ref(x) - F_cur(x)|` with asymptotic Kolmogorov survival p-value approximation (no `scipy` dependency). Defaults: warning `>= 0.10`, critical `>= 0.20`.
- **Zero-variance handling:** Constant reference features set `zero_variance=True`; return `PSI=0.0` if current matches constant, else compute 2-bin divergence.
- **Missing values:** Excluded from bin mass and tracked explicitly via `missing_count` and `missing_rate`.

## Categorical Features (TVD + Unseen Categories)
- **Total Variation Distance (TVD):** `0.5 * sum(|p_ref(c) - p_cur(c)|)` in `[0, 1]`. Defaults: warning `>= 0.10`, critical `>= 0.20`.
- **Unseen categories:** Reported explicitly in `unseen_categories` tuple.

## Prediction Distribution Drift
- **Churn / Propensity:** Tracks probability mean, median, quantiles (`p10, p25, p50, p75, p90`), PSI, KS, and optional decision-threshold positive rate shift.
- **CLV (`value_regression`):** Strictly single ISO 4217 currency; rejects mixed currencies; flags negative or non-finite outputs (`invalid_output_count > 0` escalates to `CRITICAL`).
- **Distinction:** Prediction drift indicates output distribution shift — it is **not** confirmed model accuracy loss.

## Baseline & Sample Guards
- Minimum sample counts: `30` (feature drift), `30` (prediction drift).
- When no explicit reference window or model `training_window_start/end` exists, returns `INSUFFICIENT_DATA` — **no synthetic reference baseline is ever fabricated**.
