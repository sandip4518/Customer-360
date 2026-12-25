"""Formal versioned target/label contracts with explicit follow-up completeness checks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
    reconcile_eligible_orders,
    resolve_canonical_customers,
)
from customer360_ml.features.temporal_features import TemporalWindow, require_utc

LABEL_DEFINITION_VERSION = "v1.0.0"
_ZERO = Decimal("0.00")
_TWO_DP = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class ChurnTargetResult:
    """Explicit churn target generation outcome (positive, negative, and excluded counts)."""

    label_definition_version: str
    churn_inactivity_days: int
    cutoff: datetime
    outcome_end: datetime
    data_available_through: datetime
    is_follow_up_complete: bool
    labels: dict[str, int]  # canonical_customer_id -> 1 (churn) | 0 (retained)
    excluded_reasons: dict[str, str]  # customer_id -> reason
    positive_count: int
    negative_count: int
    excluded_count: int


@dataclass(frozen=True, slots=True)
class PropensityTargetResult:
    """Explicit purchase propensity label outcome."""

    label_definition_version: str
    horizon_days: int
    cutoff: datetime
    outcome_end: datetime
    data_available_through: datetime
    is_follow_up_complete: bool
    labels: dict[str, int]  # canonical_customer_id -> 1 (purchased) | 0 (no purchase)
    excluded_reasons: dict[str, str]
    positive_count: int
    negative_count: int
    excluded_count: int


@dataclass(frozen=True, slots=True)
class ClvTargetResult:
    """Explicit single-currency future realized net CLV target outcome."""

    label_definition_version: str
    currency_code: str
    horizon_days: int
    cutoff: datetime
    outcome_end: datetime
    data_available_through: datetime
    is_follow_up_complete: bool
    targets: dict[str, Decimal]  # canonical_customer_id -> net value in (T0, T0+H]
    excluded_reasons: dict[str, str]
    sample_count: int
    excluded_count: int


def build_churn_targets(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    churn_inactivity_days: int,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    min_observation_days: int = 1,
) -> ChurnTargetResult:
    """Generate churn targets strictly distinguishing churned, retained, and excluded customers.

    - Positive (`1`): eligible prior buyer with zero eligible orders in `(T0, T0 + H]`.
    - Negative (`0`): eligible prior buyer with >= 1 eligible order in `(T0, T0 + H]`.
    - Excluded: unresolved merge, no prior purchase in observation window, insufficient tenure,
      or incomplete future follow-up (`data_available_through < T0 + H`).
    """
    require_utc(data_available_through, "data_available_through")
    if churn_inactivity_days <= 0:
        raise ValueError("churn_inactivity_days must be positive.")
    outcome_end = window.cutoff + timedelta(days=churn_inactivity_days)
    complete = data_available_through >= outcome_end

    res = resolve_canonical_customers(customers, organization_id=organization_id)
    excluded: dict[str, str] = {
        cid: "unresolved_merged_identity" for cid in res.unresolved_merged_ids
    }
    if not complete:
        for cid in res.canonical_ids:
            excluded[cid] = "incomplete_future_follow_up"
        return ChurnTargetResult(
            label_definition_version=LABEL_DEFINITION_VERSION,
            churn_inactivity_days=churn_inactivity_days,
            cutoff=window.cutoff,
            outcome_end=outcome_end,
            data_available_through=data_available_through,
            is_follow_up_complete=False,
            labels={},
            excluded_reasons=excluded,
            positive_count=0,
            negative_count=0,
            excluded_count=len(excluded),
        )

    hist_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=res,
        orders=orders,
        transactions=transactions,
        as_of=window.cutoff,
    )
    first_obs: dict[str, datetime] = {}
    has_in_window: set[str] = set()
    for o in hist_orders:
        prev = first_obs.get(o.canonical_customer_id)
        if prev is None or o.ordered_at < prev:
            first_obs[o.canonical_customer_id] = o.ordered_at
        if window.in_observation(o.ordered_at):
            has_in_window.add(o.canonical_customer_id)

    future_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=res,
        orders=orders,
        transactions=transactions,
        as_of=outcome_end,
        strictly_after=window.cutoff,
    )
    active_future = {o.canonical_customer_id for o in future_orders}

    labels: dict[str, int] = {}
    for cid in res.canonical_ids:
        if cid not in has_in_window:
            excluded[cid] = "no_eligible_observation_purchase"
            continue
        obs_days = (window.cutoff - first_obs[cid]).total_seconds() / 86400.0
        if obs_days < min_observation_days:
            excluded[cid] = "insufficient_observation_history"
            continue
        labels[cid] = 0 if cid in active_future else 1

    pos = sum(1 for v in labels.values() if v == 1)
    neg = len(labels) - pos
    return ChurnTargetResult(
        label_definition_version=LABEL_DEFINITION_VERSION,
        churn_inactivity_days=churn_inactivity_days,
        cutoff=window.cutoff,
        outcome_end=outcome_end,
        data_available_through=data_available_through,
        is_follow_up_complete=True,
        labels=labels,
        excluded_reasons=excluded,
        positive_count=pos,
        negative_count=neg,
        excluded_count=len(excluded),
    )


def build_propensity_targets(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    horizon_days: int,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    min_customer_age_days: int = 0,
) -> PropensityTargetResult:
    """Generate binary purchase propensity targets with complete follow-up enforcement."""
    require_utc(data_available_through, "data_available_through")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive.")
    outcome_end = window.cutoff + timedelta(days=horizon_days)
    complete = data_available_through >= outcome_end

    res = resolve_canonical_customers(customers, organization_id=organization_id)
    excluded: dict[str, str] = {
        cid: "unresolved_merged_identity" for cid in res.unresolved_merged_ids
    }
    if not complete:
        for cid in res.canonical_ids:
            excluded[cid] = "incomplete_future_follow_up"
        return PropensityTargetResult(
            label_definition_version=LABEL_DEFINITION_VERSION,
            horizon_days=horizon_days,
            cutoff=window.cutoff,
            outcome_end=outcome_end,
            data_available_through=data_available_through,
            is_follow_up_complete=False,
            labels={},
            excluded_reasons=excluded,
            positive_count=0,
            negative_count=0,
            excluded_count=len(excluded),
        )

    cust_map = {c.customer_id: c for c in customers if c.organization_id == organization_id}
    future_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=res,
        orders=orders,
        transactions=transactions,
        as_of=outcome_end,
        strictly_after=window.cutoff,
    )
    buyers_future = {o.canonical_customer_id for o in future_orders}

    labels: dict[str, int] = {}
    for cid in res.canonical_ids:
        rec = cust_map[cid]
        if rec.first_seen_at > window.cutoff:
            excluded[cid] = "customer_acquired_after_cutoff"
            continue
        age_days = (window.cutoff - rec.first_seen_at).total_seconds() / 86400.0
        if age_days < min_customer_age_days:
            excluded[cid] = "insufficient_observation_history"
            continue
        labels[cid] = 1 if cid in buyers_future else 0

    pos = sum(1 for v in labels.values() if v == 1)
    neg = len(labels) - pos
    return PropensityTargetResult(
        label_definition_version=LABEL_DEFINITION_VERSION,
        horizon_days=horizon_days,
        cutoff=window.cutoff,
        outcome_end=outcome_end,
        data_available_through=data_available_through,
        is_follow_up_complete=True,
        labels=labels,
        excluded_reasons=excluded,
        positive_count=pos,
        negative_count=neg,
        excluded_count=len(excluded),
    )


def build_clv_targets(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    horizon_days: int,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
) -> ClvTargetResult:
    """Generate single-currency future realized net CLV targets strictly in `(T0, T0 + H]`."""
    require_utc(data_available_through, "data_available_through")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive.")
    outcome_end = window.cutoff + timedelta(days=horizon_days)
    complete = data_available_through >= outcome_end

    res = resolve_canonical_customers(customers, organization_id=organization_id)
    excluded: dict[str, str] = {
        cid: "unresolved_merged_identity" for cid in res.unresolved_merged_ids
    }
    if not complete:
        for cid in res.canonical_ids:
            excluded[cid] = "incomplete_future_follow_up"
        return ClvTargetResult(
            label_definition_version=LABEL_DEFINITION_VERSION,
            currency_code=currency_code,
            horizon_days=horizon_days,
            cutoff=window.cutoff,
            outcome_end=outcome_end,
            data_available_through=data_available_through,
            is_follow_up_complete=False,
            targets={},
            excluded_reasons=excluded,
            sample_count=0,
            excluded_count=len(excluded),
        )

    hist_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=res,
        orders=orders,
        transactions=transactions,
        as_of=window.cutoff,
    )
    obs_buyers = {
        o.canonical_customer_id for o in hist_orders if window.in_observation(o.ordered_at)
    }

    future_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=res,
        orders=orders,
        transactions=transactions,
        as_of=outcome_end,
        strictly_after=window.cutoff,
    )
    spend: dict[str, Decimal] = {}
    for o in future_orders:
        spend[o.canonical_customer_id] = (
            spend.get(o.canonical_customer_id, _ZERO) + o.net_order_value
        )

    targets: dict[str, Decimal] = {}
    for cid in res.canonical_ids:
        if cid not in obs_buyers:
            excluded[cid] = "no_eligible_observation_purchase"
            continue
        targets[cid] = spend.get(cid, _ZERO).quantize(_TWO_DP)

    return ClvTargetResult(
        label_definition_version=LABEL_DEFINITION_VERSION,
        currency_code=currency_code,
        horizon_days=horizon_days,
        cutoff=window.cutoff,
        outcome_end=outcome_end,
        data_available_through=data_available_through,
        is_follow_up_complete=True,
        targets=targets,
        excluded_reasons=excluded,
        sample_count=len(targets),
        excluded_count=len(excluded),
    )
