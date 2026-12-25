"""Versioned feature definitions for all four Customer 360 ML models.

Phase 6 financial parity:
- Eligible orders: status IN ('paid', 'fulfilled', 'partially_refunded') AND net_order_value > 0.
- Pre-aggregated linked refunds + chargebacks by (order_id, currency_code).
- Single ISO 4217 currency per monetary feature dataset (zero cross-currency sums).
- Canonical customer identity only; unresolved merged identities excluded.
"""

from __future__ import annotations

from customer360_ml.config import CURRENT_FEATURE_SCHEMA_VERSION
from customer360_ml.contracts.features import FeatureSpec

FEATURE_SCHEMA_VERSION = CURRENT_FEATURE_SCHEMA_VERSION
FEATURE_DEFINITIONS_VERSION = "v1.0.0"

# ---- Core reusable FeatureSpec registry ----
RECENCY_DAYS = FeatureSpec(
    name="recency_days",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Days between observation cutoff T0 and last eligible purchase (<= T0).",
)

FREQUENCY = FeatureSpec(
    name="frequency",
    dtype="int64",
    nullable=False,
    missing_policy="zero_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Count of eligible orders within the observation window (<= T0).",
)

MONETARY_NET = FeatureSpec(
    name="monetary_net",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_no_eligible_purchase",
    source_table="orders,transactions",
    is_monetary=True,
    description=(
        "Net realized eligible purchase value in dataset currency within observation window."
    ),
)

AVG_ORDER_VALUE = FeatureSpec(
    name="avg_order_value",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_zero_eligible_orders",
    source_table="orders,transactions",
    is_monetary=True,
    description="Net eligible order value divided by eligible order count (None if count == 0).",
)

CUSTOMER_TENURE_DAYS = FeatureSpec(
    name="customer_tenure_days",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Days between first eligible purchase (all history <= T0) and cutoff T0.",
)

DAYS_SINCE_FIRST_PURCHASE = FeatureSpec(
    name="days_since_first_purchase",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Alias of tenure: T0 minus first eligible purchase timestamp (<= T0).",
)

DAYS_SINCE_LAST_PURCHASE = FeatureSpec(
    name="days_since_last_purchase",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="T0 minus last eligible purchase timestamp (<= T0).",
)

PURCHASE_FREQUENCY_30D = FeatureSpec(
    name="purchase_frequency_30d",
    dtype="int64",
    nullable=False,
    missing_policy="zero_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Eligible order count in trailing 30 days ending at T0.",
)

PURCHASE_FREQUENCY_90D = FeatureSpec(
    name="purchase_frequency_90d",
    dtype="int64",
    nullable=False,
    missing_policy="zero_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Eligible order count in trailing 90 days ending at T0.",
)

PURCHASE_FREQUENCY_RATE_PER_30D = FeatureSpec(
    name="purchase_frequency_per_30d",
    dtype="float64",
    nullable=False,
    missing_policy="zero_if_no_eligible_purchase",
    source_table="orders",
    is_monetary=False,
    description="Eligible orders per 30 days across the configured observation window.",
)

REFUND_RATE = FeatureSpec(
    name="refund_rate",
    dtype="float64",
    nullable=True,
    missing_policy="none_if_zero_gross_purchase_value",
    source_table="orders,transactions",
    is_monetary=False,
    description=(
        "Linked succeeded refund + chargeback value divided by eligible gross order value "
        "(None when gross value == 0; capped diagnostic flag reported for > 1.0)."
    ),
)

# ---- Model-specific feature schemas (strictly versioned) ----
SEGMENTATION_FEATURES: tuple[FeatureSpec, ...] = (
    RECENCY_DAYS,
    FREQUENCY,
    MONETARY_NET,
    AVG_ORDER_VALUE,
    CUSTOMER_TENURE_DAYS,
)

CHURN_FEATURES: tuple[FeatureSpec, ...] = (
    RECENCY_DAYS,
    FREQUENCY,
    MONETARY_NET,
    AVG_ORDER_VALUE,
    CUSTOMER_TENURE_DAYS,
    DAYS_SINCE_FIRST_PURCHASE,
    DAYS_SINCE_LAST_PURCHASE,
    PURCHASE_FREQUENCY_30D,
    PURCHASE_FREQUENCY_90D,
    PURCHASE_FREQUENCY_RATE_PER_30D,
    REFUND_RATE,
)

PROPENSITY_FEATURES: tuple[FeatureSpec, ...] = (
    RECENCY_DAYS,
    FREQUENCY,
    MONETARY_NET,
    AVG_ORDER_VALUE,
    CUSTOMER_TENURE_DAYS,
    DAYS_SINCE_FIRST_PURCHASE,
    DAYS_SINCE_LAST_PURCHASE,
    PURCHASE_FREQUENCY_30D,
    PURCHASE_FREQUENCY_90D,
    PURCHASE_FREQUENCY_RATE_PER_30D,
    REFUND_RATE,
)

CLV_FEATURES: tuple[FeatureSpec, ...] = (
    RECENCY_DAYS,
    FREQUENCY,
    MONETARY_NET,
    AVG_ORDER_VALUE,
    CUSTOMER_TENURE_DAYS,
    DAYS_SINCE_FIRST_PURCHASE,
    DAYS_SINCE_LAST_PURCHASE,
    PURCHASE_FREQUENCY_30D,
    PURCHASE_FREQUENCY_90D,
    PURCHASE_FREQUENCY_RATE_PER_30D,
    REFUND_RATE,
)

# Explicitly documented deferred/blocked features (backing tables planned for Phase 8).
BLOCKED_PHASE_8_FEATURES: tuple[dict[str, str], ...] = (
    {
        "name": "support_ticket_count_90d",
        "source_table": "support_tickets",
        "reason": "Table not implemented yet (scheduled for Phase 8).",
    },
    {
        "name": "days_since_last_ticket",
        "source_table": "support_tickets",
        "reason": "Table not implemented yet (scheduled for Phase 8).",
    },
    {
        "name": "avg_sentiment_score_90d",
        "source_table": "interactions",
        "reason": "Table not implemented yet (scheduled for Phase 8).",
    },
    {
        "name": "campaign_engagement_rate_90d",
        "source_table": "campaign_events",
        "reason": "Table not implemented yet (scheduled for Phase 8).",
    },
)
