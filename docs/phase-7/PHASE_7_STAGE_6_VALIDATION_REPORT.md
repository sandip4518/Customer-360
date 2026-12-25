# Phase 7 Stage 6 — Validation Report

**Baseline:** `442b4ad` · **Python:** `3.12.10` · **PostgreSQL:** `17` (`0006_phase7_ml_registry`) · **Hardware:** Intel i3-1115G4 (Family 6 Model 140), 8 GB RAM

## Status Summary

> Exact final full-suite regression numbers are recorded in the Final Engineering Report after running all checks post-documentation.

- **Synthetic vs. Production:** Zero production commerce data and zero production-trained models exist in `customer360` or `customer360_test`. All model training, prediction outputs, and latency numbers below are **strictly synthetic test fixtures**.

## Synthetic CPU Inference Benchmark (NOT Production Performance)

Measured in Python `3.12.10` using `time.perf_counter()` and `tracemalloc` over isolated `SYNTHETIC_TEST` fixtures (`prepare_inference_features` + `run_model_inference`):

| Model Type | Algorithm | Batch Size | Latency | Peak Python Mem | OK |
|---|---|---|---|---|---|
| `churn_classification` | `LogisticRegression` | 1 | `11.58 ms` | `12.0 KiB` | 1/1 |
| `churn_classification` | `LogisticRegression` | 25 | `31.46 ms` | `37.5 KiB` | 25/25 |
| `churn_classification` | `LogisticRegression` | 100 | `43.22 ms` | `138.6 KiB` | 100/100 |
| `purchase_propensity` | `LogisticRegression` | 1 | `14.99 ms` | `11.7 KiB` | 1/1 |
| `purchase_propensity` | `LogisticRegression` | 25 | `42.46 ms` | `36.5 KiB` | 25/25 |
| `purchase_propensity` | `LogisticRegression` | 100 | `124.66 ms` | `138.4 KiB` | 100/100 |
| `value_regression` | `RandomForestRegressor (n=100)` | 1 | `133.33 ms` | `21.0 KiB` | 1/1 |
| `value_regression` | `RandomForestRegressor (n=100)` | 25 | `130.87 ms` | `39.3 KiB` | 25/25 |
| `value_regression` | `RandomForestRegressor (n=100)` | 100 | `114.93 ms` | `139.5 KiB` | 100/100 |

## Known Limitations
- Production inference awaits real ingested commerce datasets and Stage-authorized production training orchestration.
- In-process LRU model cache is local to each backend worker process (no shared Redis cache).
- No async background job queue; batch requests are capped at `ML_INFERENCE_MAX_BATCH_SIZE=100`.
- `sklearn` `LogisticRegression` emits a `FutureWarning` regarding `C` deprecation in scikit-learn `1.10`.
