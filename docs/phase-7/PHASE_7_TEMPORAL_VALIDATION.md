# Phase 7 — Temporal Validation & Leakage Prevention (Stage 3)

**Module:** `ml/customer360_ml/features/temporal_features.py`

## 1. Point-in-Time Window Contract

For every observation cutoff `T0` (timezone-aware UTC):

```text
[ observation_start ────────── observation_end <= T0 ]   ( target_start > T0 ────────── target_end <= T0 + H ]
   ▲ Features computed strictly from events <= T0           ▲ Labels/targets computed strictly from (T0, T0 + H]
```

Enforced invariants in `TemporalWindow.__post_init__` (and mirrored in `FeatureDatasetContract`):
1. Naive (timezone-less) timestamps are **rejected** with `ValueError`.
2. `observation_start <= observation_end <= T0`.
3. `target_start > T0` and `target_start <= target_end`.
4. `observation_end < target_start` (zero overlap).
5. `horizon_days > 0` and `lookback_days > 0`.

## 2. Subtle Future-Refund Leakage Guard

In `reconcile_eligible_orders(..., as_of=T0)`:
- Linked `refund` and `chargeback` rows are filtered to **`t.occurred_at <= as_of`**.
- Therefore, a refund or chargeback arriving **after** `T0` against an order placed *before* `T0` cannot retroactively alter historical `monetary_net`, `avg_order_value`, or `refund_rate` as known at `T0`.
- Verified explicitly by `test_future_orders_and_future_refunds_never_leak_into_historical_features`.

## 3. Rolling Cutoffs for Stage 4 Temporal Splits

`build_rolling_cutoffs(earliest_cutoff, latest_cutoff, step_days)` produces deterministic ascending UTC cutoffs so Stage 4 trains strictly on earlier snapshots and evaluates on later holdout snapshots — never random shuffling across customer timelines.
