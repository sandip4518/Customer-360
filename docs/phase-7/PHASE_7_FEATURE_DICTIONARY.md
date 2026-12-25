# Phase 7 — Feature Dictionary (`v1.0.0`)

**Feature Schema Version:** `v1.0.0` · **Definitions Version:** `v1.0.0`  
**Currency Policy:** Single ISO 4217 currency per monetary dataset (no FX conversion).

| Feature | Type | Nullable | Missing Policy | Source | Formula / Meaning | Models |
|---|---|---|---|---|---|---|
| `recency_days` | `float64` | Yes | `None` if no eligible purchase `<= T0` | `orders` | `(T0 - MAX(ordered_at)) / 86400` | Seg, Churn, Prop, CLV |
| `frequency` | `int64` | No | `0` if none in obs window | `orders` | Eligible order count in `[obs_start, obs_end]` | Seg, Churn, Prop, CLV |
| `monetary_net` | `float64` | Yes | `None` if none in obs window | `orders, transactions` | `SUM(net_order_value)` in dataset currency (obs window) | Seg, Churn, Prop, CLV |
| `avg_order_value` | `float64` | Yes | `None` if `frequency == 0` | `orders, transactions` | `monetary_net / frequency` (obs window) | Seg, Churn, Prop, CLV |
| `customer_tenure_days` | `float64` | Yes | `None` if no eligible purchase `<= T0` | `orders` | `(T0 - MIN(ordered_at)) / 86400` (all history `<= T0`) | Seg, Churn, Prop, CLV |
| `days_since_first_purchase` | `float64` | Yes | `None` if no eligible purchase `<= T0` | `orders` | Explicit alias of tenure | Churn, Prop, CLV |
| `days_since_last_purchase` | `float64` | Yes | `None` if no eligible purchase `<= T0` | `orders` | Explicit alias of recency | Churn, Prop, CLV |
| `purchase_frequency_30d` | `int64` | No | `0` | `orders` | Eligible order count in `[T0 - 30d, T0]` | Churn, Prop, CLV |
| `purchase_frequency_90d` | `int64` | No | `0` | `orders` | Eligible order count in `[T0 - 90d, T0]` | Churn, Prop, CLV |
| `purchase_frequency_per_30d` | `float64` | No | `0.0` | `orders` | `(frequency / obs_span_days) * 30` | Churn, Prop, CLV |
| `refund_rate` | `float64` | Yes | `None` if gross value `== 0` | `orders, transactions` | Linked succeeded `refund + chargeback` ÷ gross order value | Churn, Prop, CLV |

## Target Definitions (Kept Separate from Feature Matrix)

| Model | Target / Label | Window |
|---|---|---|
| `kmeans_segmentation` | Unsupervised (`None`) | — |
| `churn_classification` | `1` if zero eligible orders in `(T0, T0 + H]`, else `0` (prior buyers only) | `(T0, T0 + H]` |
| `purchase_propensity` | `1` if `>= 1` eligible order in `(T0, T0 + H]`, else `0` (all canonical customers) | `(T0, T0 + H]` |
| `value_regression` | Net eligible order value in dataset currency inside `(T0, T0 + H]` (`0.00` if none) | `(T0, T0 + H]` |
