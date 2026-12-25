# Phase 7 — Feature Engineering Architecture (Stage 3)

**Status:** Implemented & verified on `SYNTHETIC_TEST` fixtures (zero model training, zero migrations, zero API endpoints).  
**Schema Version:** `v1.0.0` · **Definitions Version:** `v1.0.0` · **Package:** `ml/customer360_ml/features/`

## 1. Module Structure

| Module | Responsibility |
|---|---|
| `feature_definitions.py` | Versioned `FeatureSpec` registry, model-specific feature tuples, and deferred Phase 8 CX feature list |
| `temporal_features.py` | `TemporalWindow`, UTC validation, observation/historical/target filters, rolling cutoff builder |
| `customer_features.py` | Framework-agnostic records, bounded cycle-safe canonical resolution, deduplication, Phase 6-faithful `Decimal` order reconciliation, behavioural feature rows |
| `validation.py` | `validate_feature_dataset()` returning `DatasetValidationReport` with `DataReadinessStatus`, missing/NaN/Inf/duplicate/currency/IQR-outlier/class-balance checks |
| `dataset_builder.py` | Four independent dataset builders (`segmentation`, `churn`, `propensity`, `clv`) returning `BuiltFeatureDataset` (`FeatureDatasetContract` + `DatasetValidationReport`) |

## 2. Design Principles

- **Phase 6 financial parity:** Pre-aggregates succeeded `refund` + `chargeback` rows by `(order_id, currency_code)` *strictly* with `occurred_at <= as_of`; filters `order_status IN ('paid','fulfilled','partially_refunded')` AND `net_order_value > 0`; ignores `pending`/`failed` transactions and `cancelled`/`refunded` orders.
- **Canonical identity & tenant scoping:** Resolves merged stubs strictly within `organization_id` (cycle-safe, `depth < 10`); **excludes** unresolved merged stubs from feature datasets.
- **Currency isolation:** Single ISO 4217 `currency_code` per dataset; records in other currencies are excluded and reported via `MIXED_CURRENCY_EXCLUDED`.
- **Missing vs zero semantics:** Customers with no eligible purchases receive `None` for `recency_days`, `monetary_net`, `avg_order_value`, `customer_tenure_days`, and `refund_rate` — while order counts (`frequency`, `purchase_frequency_30d`, `purchase_frequency_90d`, `purchase_frequency_per_30d`) receive genuine `0`.
- **Outlier policy:** IQR outliers (`Q1 - 1.5·IQR`, `Q3 + 1.5·IQR`) are **flagged** (`OUTLIERS_DETECTED`) and preserved for downstream scaling/clipping in Stage 4 rather than silently dropped.
- **Empty production data:** Returns `DataReadinessStatus.INSUFFICIENT_DATA` (`EMPTY_DATASET`) — never fabricates synthetic rows.

## 3. Deferred / Blocked Features (Phase 8)

- `support_ticket_count_90d` (`support_tickets` — Phase 8)
- `days_since_last_ticket` (`support_tickets` — Phase 8)
- `avg_sentiment_score_90d` (`interactions` — Phase 8)
- `campaign_engagement_rate_90d` (`campaign_events` — Phase 8)
