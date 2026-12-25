"""Deterministic currency-specific RFM scoring with tie handling & small-dataset fallback."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

ScoringMethod = Literal["percentile_tied", "small_dataset_minmax_fallback"]


@dataclass(frozen=True, slots=True)
class RfmRawRow:
    """One canonical purchasing customer's raw RFM values within a single currency."""

    customer_id: uuid.UUID
    full_name: str | None
    primary_email: str | None
    recency_days: int
    frequency: int
    monetary: Decimal


@dataclass(frozen=True, slots=True)
class RfmScoredRow:
    """RFM raw metrics paired with deterministic 1-5 scores and segment label."""

    customer_id: uuid.UUID
    full_name: str | None
    primary_email: str | None
    currency_code: str
    recency_days: int
    frequency: int
    monetary: Decimal
    r_score: int
    f_score: int
    m_score: int
    rfm_code: str
    segment: str


def _bucket_from_fraction(frac: Decimal) -> int:
    if frac < Decimal("0.2"):
        return 1
    if frac < Decimal("0.4"):
        return 2
    if frac < Decimal("0.6"):
        return 3
    if frac < Decimal("0.8"):
        return 4
    return 5


def _score_dimension(
    values: list[Decimal],
    *,
    invert: bool,
) -> tuple[dict[Decimal, int], ScoringMethod]:
    """Map exact Decimal values to 1..5 scores deterministically with equal scores for ties.

    - Primary (`>= 5` distinct values): percentile rank (`count(v <= x) - 1` / `n - 1`, or
      inverted for Recency where lower days is better). Tied values always share one score.
    - Small-dataset fallback (`< 5` distinct values):
      - All values tied (`min == max`) -> neutral midpoint `3`.
      - Otherwise linear min-max scaling `1 + round(4 * (x - min) / (max - min))` (inverted for R).
    """
    if not values:
        return {}, "small_dataset_minmax_fallback"

    distinct = sorted(set(values))
    if len(distinct) == 1:
        return {distinct[0]: 3}, "small_dataset_minmax_fallback"

    if len(distinct) < 5:
        v_min = distinct[0]
        v_max = distinct[-1]
        span = v_max - v_min
        mapping: dict[Decimal, int] = {}
        for x in distinct:
            ratio = (x - v_min) / span
            if invert:
                ratio = Decimal("1") - ratio
            scaled = int((Decimal("1") + Decimal("4") * ratio).to_integral_value())
            mapping[x] = max(1, min(5, scaled))
        return mapping, "small_dataset_minmax_fallback"

    n = len(values)
    denom = Decimal(n - 1)
    mapping = {}
    for x in distinct:
        if invert:
            # Lower value (fewer recency days) -> higher fraction -> score 5.
            rank_better = sum(1 for v in values if v > x)
            frac = Decimal(rank_better) / denom
        else:
            rank_le = sum(1 for v in values if v < x)
            frac = Decimal(rank_le) / denom
        mapping[x] = _bucket_from_fraction(frac)
    return mapping, "percentile_tied"


def classify_rfm_segment(r: int, f: int, m: int) -> str:
    """Priority-ordered, transparent business-rule segment mapping."""
    if r >= 4 and f >= 4 and m >= 4:
        return "Champions"
    if f >= 4 and r >= 3:
        return "Loyal Customers"
    if r >= 4 and f == 1:
        return "New Customers"
    if r >= 3 and f >= 2:
        return "Potential Loyalists"
    if r <= 2 and f >= 3:
        return "At Risk"
    if r <= 2 and f <= 2:
        return "Hibernating"
    return "Needs Attention"


def score_rfm_rows(
    rows: list[RfmRawRow],
    *,
    currency_code: str,
) -> tuple[list[RfmScoredRow], dict[str, ScoringMethod]]:
    """Score a single-currency batch of raw RFM customer rows deterministically."""
    if not rows:
        return [], {
            "recency": "small_dataset_minmax_fallback",
            "frequency": "small_dataset_minmax_fallback",
            "monetary": "small_dataset_minmax_fallback",
        }

    r_vals = [Decimal(row.recency_days) for row in rows]
    f_vals = [Decimal(row.frequency) for row in rows]
    m_vals = [row.monetary for row in rows]

    r_map, r_method = _score_dimension(r_vals, invert=True)
    f_map, f_method = _score_dimension(f_vals, invert=False)
    m_map, m_method = _score_dimension(m_vals, invert=False)

    scored: list[RfmScoredRow] = []
    for row in rows:
        r_s = r_map[Decimal(row.recency_days)]
        f_s = f_map[Decimal(row.frequency)]
        m_s = m_map[row.monetary]
        scored.append(
            RfmScoredRow(
                customer_id=row.customer_id,
                full_name=row.full_name,
                primary_email=row.primary_email,
                currency_code=currency_code,
                recency_days=row.recency_days,
                frequency=row.frequency,
                monetary=row.monetary,
                r_score=r_s,
                f_score=f_s,
                m_score=m_s,
                rfm_code=f"{r_s}{f_s}{m_s}",
                segment=classify_rfm_segment(r_s, f_s, m_s),
            )
        )
    scored.sort(key=lambda s: (-s.monetary, s.recency_days, str(s.customer_id)))
    return scored, {"recency": r_method, "frequency": f_method, "monetary": m_method}
