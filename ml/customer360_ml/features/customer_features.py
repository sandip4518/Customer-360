"""Framework-agnostic customer behavioural feature computation (Phase 6 parity + UTC T0)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from customer360_ml.features.temporal_features import TemporalWindow, require_utc

ELIGIBLE_ORDER_STATUSES = frozenset({"paid", "fulfilled", "partially_refunded"})
EXCLUDED_LIFECYCLE_STATUSES = frozenset({"merged", "archived"})
_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_ZERO = Decimal("0.00")
_TWO_DP = Decimal("0.01")
_FOUR_DP = Decimal("0.0001")
_MAX_MERGE_DEPTH = 10


@dataclass(frozen=True, slots=True)
class CustomerRecord:
    """Minimal validated customer input record (zero ORM/DB coupling)."""

    customer_id: str
    organization_id: str
    lifecycle_status: str
    first_seen_at: datetime
    merged_into_customer_id: str | None = None

    def __post_init__(self) -> None:
        require_utc(self.first_seen_at, "CustomerRecord.first_seen_at")


@dataclass(frozen=True, slots=True)
class OrderRecord:
    """Minimal validated order input record mirroring Phase 6 commerce semantics."""

    order_id: str
    organization_id: str
    customer_id: str
    source_system_id: str
    external_order_id: str
    order_status: str
    currency_code: str
    total_amount: Decimal
    ordered_at: datetime

    def __post_init__(self) -> None:
        require_utc(self.ordered_at, "OrderRecord.ordered_at")
        if not _ISO_CURRENCY_RE.match(self.currency_code):
            raise ValueError(f"Invalid ISO currency_code: {self.currency_code!r}")


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    """Minimal validated transaction input record mirroring Phase 6 commerce semantics."""

    transaction_id: str
    organization_id: str
    customer_id: str
    source_system_id: str
    external_transaction_id: str
    transaction_type: str  # 'payment', 'refund', 'chargeback', 'adjustment'
    status: str  # 'succeeded', 'pending', 'failed'
    currency_code: str
    amount: Decimal
    occurred_at: datetime
    order_id: str | None = None

    def __post_init__(self) -> None:
        require_utc(self.occurred_at, "TransactionRecord.occurred_at")
        if not _ISO_CURRENCY_RE.match(self.currency_code):
            raise ValueError(f"Invalid ISO currency_code: {self.currency_code!r}")


@dataclass(frozen=True, slots=True)
class CanonicalResolutionResult:
    """Result of bounded, cycle-safe, tenant-scoped canonical customer resolution."""

    id_map: dict[str, str]
    canonical_ids: tuple[str, ...]
    unresolved_merged_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReconciledOrder:
    """One deduplicated, point-in-time eligible order attributed to a canonical customer."""

    order_id: str
    canonical_customer_id: str
    currency_code: str
    gross_amount: Decimal
    linked_refund_amount: Decimal
    net_order_value: Decimal
    ordered_at: datetime


def resolve_canonical_customers(
    customers: list[CustomerRecord],
    *,
    organization_id: str,
) -> CanonicalResolutionResult:
    """Resolve merged stubs strictly within `organization_id` (cycle-safe, depth < 10)."""
    org_customers = {c.customer_id: c for c in customers if c.organization_id == organization_id}
    id_map: dict[str, str] = {}
    unresolved: set[str] = set()
    canonical_set: set[str] = set()

    for cid, rec in sorted(org_customers.items()):
        cur = rec
        visited: set[str] = {cid}
        depth = 0
        while (
            cur.lifecycle_status == "merged"
            and cur.merged_into_customer_id is not None
            and depth < _MAX_MERGE_DEPTH
        ):
            nxt_id = cur.merged_into_customer_id
            if nxt_id in visited or nxt_id not in org_customers:
                break
            visited.add(nxt_id)
            cur = org_customers[nxt_id]
            depth += 1

        if cur.lifecycle_status == "merged":
            unresolved.add(cid)
            continue
        id_map[cid] = cur.customer_id
        if cur.lifecycle_status not in EXCLUDED_LIFECYCLE_STATUSES:
            canonical_set.add(cur.customer_id)

    return CanonicalResolutionResult(
        id_map=id_map,
        canonical_ids=tuple(sorted(canonical_set)),
        unresolved_merged_ids=tuple(sorted(unresolved)),
    )


def deduplicate_orders(
    orders: list[OrderRecord],
    *,
    organization_id: str,
) -> list[OrderRecord]:
    """Keep one deterministic order per `(source_system_id, external_order_id)`."""
    seen: dict[tuple[str, str], OrderRecord] = {}
    for o in sorted(orders, key=lambda r: (r.ordered_at, r.order_id)):
        if o.organization_id != organization_id:
            continue
        key = (o.source_system_id, o.external_order_id)
        if key not in seen:
            seen[key] = o
    return list(seen.values())


def deduplicate_transactions(
    transactions: list[TransactionRecord],
    *,
    organization_id: str,
) -> list[TransactionRecord]:
    """Keep one deterministic transaction per `(source_system_id, external_transaction_id)`."""
    seen: dict[tuple[str, str], TransactionRecord] = {}
    for t in sorted(transactions, key=lambda r: (r.occurred_at, r.transaction_id)):
        if t.organization_id != organization_id:
            continue
        key = (t.source_system_id, t.external_transaction_id)
        if key not in seen:
            seen[key] = t
    return list(seen.values())


def reconcile_eligible_orders(
    *,
    organization_id: str,
    currency_code: str,
    resolution: CanonicalResolutionResult,
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    as_of: datetime,
    start_inclusive: datetime | None = None,
    strictly_after: datetime | None = None,
) -> list[ReconciledOrder]:
    """Reconcile eligible orders strictly up to `as_of` (zero future refund/order leakage).

    Mirrors Phase 6 rules:
    - Pre-aggregates succeeded `refund` + `chargeback` rows by `(order_id, currency_code)`
      strictly with `occurred_at <= as_of`.
    - Filters `order_status IN ('paid', 'fulfilled', 'partially_refunded')` AND `net > 0`.
    - Excludes unresolved merged identities.
    """
    require_utc(as_of, "as_of")
    dedup_orders = deduplicate_orders(orders, organization_id=organization_id)
    dedup_tx = deduplicate_transactions(transactions, organization_id=organization_id)

    # Pre-aggregate linked succeeded refunds/chargebacks up to `as_of` ONLY (no future leakage).
    refunds_by_order: dict[tuple[str, str], Decimal] = {}
    for t in dedup_tx:
        if (
            t.order_id is None
            or t.status != "succeeded"
            or t.transaction_type not in {"refund", "chargeback"}
            or t.currency_code != currency_code
            or t.occurred_at > as_of
        ):
            continue
        key = (t.order_id, t.currency_code)
        refunds_by_order[key] = refunds_by_order.get(key, _ZERO) + t.amount

    reconciled: list[ReconciledOrder] = []
    for o in dedup_orders:
        if o.currency_code != currency_code:
            continue
        if o.order_status not in ELIGIBLE_ORDER_STATUSES:
            continue
        if o.ordered_at > as_of:
            continue
        if start_inclusive is not None and o.ordered_at < start_inclusive:
            continue
        if strictly_after is not None and o.ordered_at <= strictly_after:
            continue
        canonical_id = resolution.id_map.get(o.customer_id)
        if canonical_id is None:
            continue  # excludes unresolved merged stubs & cross-tenant IDs
        refunded = refunds_by_order.get((o.order_id, o.currency_code), _ZERO)
        net_val = (o.total_amount - refunded).quantize(_TWO_DP)
        if net_val <= _ZERO:
            continue
        reconciled.append(
            ReconciledOrder(
                order_id=o.order_id,
                canonical_customer_id=canonical_id,
                currency_code=o.currency_code,
                gross_amount=o.total_amount.quantize(_TWO_DP),
                linked_refund_amount=refunded.quantize(_TWO_DP),
                net_order_value=net_val,
                ordered_at=o.ordered_at,
            )
        )
    reconciled.sort(key=lambda r: (r.ordered_at, r.order_id))
    return reconciled


def _days_between(later: datetime, earlier: datetime) -> float:
    return round(max(0.0, (later - earlier).total_seconds() / 86400.0), 4)


def compute_customer_feature_rows(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    purchasing_only: bool = False,
) -> tuple[tuple[str, ...], tuple[dict[str, Any], ...], CanonicalResolutionResult]:
    """Compute deterministic point-in-time feature rows strictly using events `<= T0`."""
    if not _ISO_CURRENCY_RE.match(currency_code):
        raise ValueError(f"currency_code must be a 3-letter ISO 4217 code; got {currency_code!r}")

    resolution = resolve_canonical_customers(customers, organization_id=organization_id)

    # All eligible orders <= T0 (for tenure, first/last purchase, and 30d/90d counts).
    all_hist_orders = reconcile_eligible_orders(
        organization_id=organization_id,
        currency_code=currency_code,
        resolution=resolution,
        orders=orders,
        transactions=transactions,
        as_of=window.cutoff,
    )

    hist_by_cust: dict[str, list[ReconciledOrder]] = {}
    for o in all_hist_orders:
        hist_by_cust.setdefault(o.canonical_customer_id, []).append(o)

    obs_span_days = max(
        1.0, (window.observation_end - window.observation_start).total_seconds() / 86400.0
    )
    cutoff_30d = window.cutoff - timedelta(days=30)
    cutoff_90d = window.cutoff - timedelta(days=90)

    cust_ids_out: list[str] = []
    rows_out: list[dict[str, Any]] = []

    for cid in resolution.canonical_ids:
        cust_hist = hist_by_cust.get(cid, [])
        obs_orders = [o for o in cust_hist if window.in_observation(o.ordered_at)]

        if purchasing_only and not obs_orders:
            continue

        freq = len(obs_orders)
        freq_30d = sum(1 for o in cust_hist if cutoff_30d <= o.ordered_at <= window.cutoff)
        freq_90d = sum(1 for o in cust_hist if cutoff_90d <= o.ordered_at <= window.cutoff)
        freq_rate_30d = round((freq / obs_span_days) * 30.0, 4)

        if cust_hist:
            first_ts = min(o.ordered_at for o in cust_hist)
            last_ts = max(o.ordered_at for o in cust_hist)
            tenure = _days_between(window.cutoff, first_ts)
            recency = _days_between(window.cutoff, last_ts)
        else:
            tenure = None
            recency = None

        if obs_orders:
            gross_sum = sum((o.gross_amount for o in obs_orders), _ZERO)
            refund_sum = sum((o.linked_refund_amount for o in obs_orders), _ZERO)
            net_sum = sum((o.net_order_value for o in obs_orders), _ZERO)
            monetary_net: float | None = float(net_sum.quantize(_TWO_DP))
            aov: float | None = float((net_sum / Decimal(freq)).quantize(_TWO_DP))
            refund_rate: float | None = (
                float((refund_sum / gross_sum).quantize(_FOUR_DP)) if gross_sum > _ZERO else None
            )
        else:
            # Explicit None (missing) — distinct from valid numeric 0.00!
            monetary_net = None
            aov = None
            refund_rate = None

        cust_ids_out.append(cid)
        rows_out.append(
            {
                "recency_days": recency,
                "frequency": freq,
                "monetary_net": monetary_net,
                "avg_order_value": aov,
                "customer_tenure_days": tenure,
                "days_since_first_purchase": tenure,
                "days_since_last_purchase": recency,
                "purchase_frequency_30d": freq_30d,
                "purchase_frequency_90d": freq_90d,
                "purchase_frequency_per_30d": freq_rate_30d,
                "refund_rate": refund_rate,
            }
        )

    return tuple(cust_ids_out), tuple(rows_out), resolution
