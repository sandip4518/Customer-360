# Phase 7 — Temporal Model Validation (Stage 4)

**Module:** `ml/customer360_ml/training/validation.py`

## 1. Three-Partition Timeline

```text
[ train_obs <= T_train ] ( train_label <= T_train+H )
                                  │
                                  ▼  (T_train + H <= T_val)
                 [ val_obs <= T_val ] ( val_label <= T_val+H )
                                                   │
                                                   ▼  (T_val + H <= T_holdout)
                                  [ holdout_obs <= T_holdout ] ( holdout_label <= T_holdout+H )
```

`TemporalSplitWindows` enforces:
1. `train_cutoff + horizon_days <= validation_cutoff` (training labels fully observable before validation starts).
2. `validation_cutoff + horizon_days <= holdout_cutoff` (validation labels fully observable before holdout starts).

## 2. Temporal Validation vs Customer-Group Isolation

- **Temporal validation** prevents *future time leakage* (never using post-cutoff orders, refunds, chargebacks, or labels).
- **Customer-group isolation** (`require_disjoint_customers=True` in `assert_temporal_partition_ordering`) optionally verifies *zero canonical customer overlap* across partitions when strict out-of-customer generalization is required (e.g., cold-start cohorts).
