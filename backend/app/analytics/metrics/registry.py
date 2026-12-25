"""Centralized metric definition registry (single source of truth for formulas & semantics)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MetricAvailability = Literal["available", "insufficient_data", "unavailable"]


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    """Immutable documentation metadata returned alongside API metric payloads."""

    key: str
    name: str
    business_meaning: str
    formula: str
    sources: tuple[str, ...]
    included: str
    excluded: str
    currency_rule: str
    limitations: str


METRIC_REGISTRY: dict[str, MetricDefinition] = {
    "total_customers": MetricDefinition(
        key="total_customers",
        name="Total Customers",
        business_meaning=(
            "Distinct canonical customers owned by the organization (not purchasing customers)."
        ),
        formula="COUNT(DISTINCT canonical_id)",
        sources=("customers",),
        included="lifecycle_status NOT IN ('merged', 'archived') and first_seen_at <= as_of",
        excluded="merged stubs and archived profiles",
        currency_rule="Non-monetary count",
        limitations=(
            "Anonymized customers retained for legal/financial audit are tracked separately."
        ),
    ),
    "new_customers": MetricDefinition(
        key="new_customers",
        name="New Customers",
        business_meaning="Canonical customers first observed within the reporting window.",
        formula="COUNT(DISTINCT canonical_id) WHERE first_seen_at BETWEEN start AND end",
        sources=("customers",),
        included="lifecycle_status NOT IN ('merged', 'archived')",
        excluded="merged stubs and archived profiles",
        currency_rule="Non-monetary count",
        limitations="Merging preserves the earliest first_seen_at so merges do not inflate count.",
    ),
    "active_customers": MetricDefinition(
        key="active_customers",
        name="Active Customers (Commerce)",
        business_meaning=(
            "Canonical customers with at least one eligible order or succeeded payment "
            "in the trailing activity window."
        ),
        formula="COUNT(DISTINCT canonical_id with qualifying activity in [as_of - window, as_of])",
        sources=("customers", "orders", "transactions"),
        included="eligible orders (net > 0) and succeeded payment transactions",
        excluded="pending/failed payments, cancelled/refunded orders, imported records",
        currency_rule="Non-monetary count (activity across all currencies)",
        limitations=(
            "Commerce-only; support tickets and website interactions are deferred to Phase 8."
        ),
    ),
    "net_revenue": MetricDefinition(
        key="net_revenue",
        name="Net Revenue",
        business_meaning=(
            "Net realized cash flow from succeeded payments minus refunds/chargebacks."
        ),
        formula="SUM(payment) - SUM(linked refund + chargeback) - SUM(reconciled unlinked refund)",
        sources=("transactions", "customers"),
        included="status='succeeded' and type IN ('payment','refund','chargeback')",
        excluded=(
            "pending/failed tx, adjustment (ambiguous sign), "
            "and unlinked refunds without a prior payment in same currency"
        ),
        currency_rule="Strictly grouped by ISO 4217 currency_code (no FX conversion)",
        limitations="adjustment transactions are excluded and surfaced as data-quality warnings.",
    ),
    "aov": MetricDefinition(
        key="aov",
        name="Average Order Value (AOV)",
        business_meaning="Average net value across eligible completed orders.",
        formula="SUM(net_order_value) / NULLIF(COUNT(eligible_orders), 0)",
        sources=("orders", "transactions"),
        included=(
            "order_status IN ('paid','fulfilled','partially_refunded') with net_order_value > 0"
        ),
        excluded=("pending, cancelled, refunded, and orders fully reversed by refunds/chargebacks"),
        currency_rule="Strictly grouped by ISO 4217 currency_code",
        limitations="Uses pre-aggregated (order_id, currency_code) refund/chargeback join.",
    ),
    "historical_clv": MetricDefinition(
        key="historical_clv",
        name="Historical CLV (Realized)",
        business_meaning=(
            "Average net realized revenue per distinct purchasing customer (NOT predictive CLV)."
        ),
        formula="SUM(net_realized_revenue) / NULLIF(COUNT(DISTINCT purchasing_customers), 0)",
        sources=("customers", "transactions"),
        included="succeeded payment - refund - chargeback (reconciled unlinked refunds included)",
        excluded="pending/failed tx, ambiguous adjustments, non-purchasing customers",
        currency_rule="Strictly grouped by ISO 4217 currency_code",
        limitations="Descriptive historical metric only; predictive LTV belongs to Phase 7.",
    ),
    "repeat_purchase_rate": MetricDefinition(
        key="repeat_purchase_rate",
        name="Repeat Purchase Rate",
        business_meaning="Share of purchasing customers with at least 2 eligible orders in window.",
        formula="(COUNT(customers >= 2 eligible orders) / NULLIF(COUNT(>= 1 eligible), 0)) * 100",
        sources=("orders", "transactions"),
        included="eligible orders with net_order_value > 0",
        excluded="pending, cancelled, refunded, and fully reversed chargeback orders",
        currency_rule="Non-monetary percentage (optional currency filter)",
        limitations="Non-purchasing leads are excluded from the denominator.",
    ),
    "cohort_retention": MetricDefinition(
        key="cohort_retention",
        name="Monthly Cohort Retention",
        business_meaning=(
            "Share of customers acquired in month c (first eligible purchase) who place "
            "an eligible order in follow-up month k."
        ),
        formula="(active_cohort_customers_in_k / NULLIF(initial_cohort_size, 0)) * 100",
        sources=("orders", "transactions"),
        included="eligible orders with net_order_value > 0",
        excluded="cancelled, pending, refunded, and fully reversed orders",
        currency_rule="Non-monetary percentage (optional currency filter)",
        limitations="Current calendar month cohorts are marked is_partial=true.",
    ),
    "descriptive_churn": MetricDefinition(
        key="descriptive_churn",
        name="Descriptive Churn Rate (Inactivity)",
        business_meaning=(
            "Share of previously purchasing customers with no eligible purchase during the "
            "inactivity threshold window (NOT predictive churn)."
        ),
        formula=(
            "(COUNT(buyers before cutoff with 0 eligible orders in (cutoff, as_of]) / "
            "NULLIF(COUNT(buyers before cutoff), 0)) * 100"
        ),
        sources=("organizations", "customers", "orders", "transactions"),
        included="canonical customers with >= 1 eligible order before cutoff = as_of - threshold",
        excluded="newly acquired customers whose first purchase occurred after cutoff",
        currency_rule="Non-monetary percentage",
        limitations="Uses organizations.churn_inactivity_days (default 90 days).",
    ),
    "rfm_segmentation": MetricDefinition(
        key="rfm_segmentation",
        name="RFM Segmentation (Deterministic)",
        business_meaning=(
            "Business-rule Recency, Frequency, Monetary 1-5 scoring strictly per currency."
        ),
        formula="Percentile rank with tie equality (>=5 distinct) or min-max fallback (<5)",
        sources=("orders", "transactions"),
        included="canonical customers with >= 1 eligible order (net > 0) in window",
        excluded="non-purchasing customers and orders in other currencies",
        currency_rule="Strictly single currency_code (defaults to org.default_currency)",
        limitations="Deterministic business rules; not K-Means ML clustering (Phase 7).",
    ),
}
