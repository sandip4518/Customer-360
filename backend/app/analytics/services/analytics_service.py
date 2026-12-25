"""PostgreSQL-backed Customer 360 analytical query and metric calculation service.

Every query is strictly tenant-scoped (`organization_id`), parameterized (no string interpolation
of user inputs), and relies on the shared CTEs in `app.analytics.queries.foundation`.
"""

from __future__ import annotations

import math
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.analytics.metrics.registry import METRIC_REGISTRY
from app.analytics.queries.foundation import (
    CANONICAL_CUSTOMER_CTE,
    CUSTOMER_HAS_PAYMENT_CTE,
    ELIGIBLE_ORDERS_CTE,
    PREAGG_ORDER_REFUNDS_CTE,
    RECONCILED_TX_CTE,
    collect_data_quality_warnings,
)
from app.analytics.schemas.analytics import (
    AnalyticsOverviewResponse,
    AovResponse,
    AvailabilityStatus,
    ChurnResponse,
    ClvResponse,
    CohortRetentionCell,
    CohortRetentionResponse,
    CohortRetentionRow,
    CurrencyMetricValue,
    CustomerMetricsResponse,
    DataQualityWarning,
    RepeatPurchaseRateResponse,
    ReportingPeriod,
    RevenueTrendPoint,
    RevenueTrendsResponse,
    RfmCustomerItem,
    RfmResponse,
    RfmSegmentsResponse,
    RfmSegmentSummary,
)
from app.analytics.utils.rfm import RfmRawRow, score_rfm_rows
from app.core.exceptions import ValidationAppError

Granularity = Literal["day", "week", "month"]
_ALLOWED_GRANULARITIES: dict[str, Granularity] = {
    "day": "day",
    "week": "week",
    "month": "month",
}
_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_ZERO = Decimal("0.00")
_TWO_DP = Decimal("0.01")

RFM_SEGMENT_RULES: dict[str, str] = {
    "Champions": "R >= 4, F >= 4, M >= 4",
    "Loyal Customers": "F >= 4, R >= 3",
    "New Customers": "R >= 4, F = 1",
    "Potential Loyalists": "R >= 3, F >= 2",
    "At Risk": "R <= 2, F >= 3",
    "Hibernating": "R <= 2, F <= 2",
    "Needs Attention": "All other R/F/M combinations",
}
_SEGMENT_ORDER = list(RFM_SEGMENT_RULES.keys())

UNAVAILABLE_CAPABILITIES: list[dict[str, Any]] = [
    {
        "key": "cx_activity",
        "label": "Support & Interaction Activity",
        "availability": "unavailable",
        "reason": "support_tickets and interactions tables are scheduled for Phase 8.",
    },
    {
        "key": "predictive_ml",
        "label": "Predictive Churn, Predictive CLV & ML Clustering",
        "availability": "unavailable",
        "reason": "customer_predictions and ML pipelines are scheduled for Phase 7.",
    },
    {
        "key": "campaign_attribution",
        "label": "Campaign Performance & Attribution",
        "availability": "unavailable",
        "reason": "campaigns and campaign_events tables are scheduled for Phase 8.",
    },
]


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _normalize_currency(currency: str | None) -> str | None:
    if currency is None:
        return None
    cleaned = currency.strip().upper()
    if not cleaned:
        return None
    if not _ISO_CURRENCY_RE.match(cleaned):
        raise ValidationAppError(
            message="currency must be a valid 3-letter ISO 4217 code (e.g., USD, INR, EUR)."
        )
    return cleaned


def _validate_window(
    start_at: datetime | None,
    end_at: datetime | None,
) -> tuple[datetime | None, datetime | None, datetime]:
    s_utc = _ensure_utc(start_at)
    e_utc = _ensure_utc(end_at)
    if s_utc is not None and e_utc is not None and s_utc > e_utc:
        raise ValidationAppError(message="start_at must be less than or equal to end_at.")
    as_of = e_utc if e_utc is not None else datetime.now(UTC)
    return s_utc, e_utc, as_of


def _validate_granularity(granularity: str) -> Granularity:
    cleaned = granularity.strip().lower()
    if cleaned not in _ALLOWED_GRANULARITIES:
        raise ValidationAppError(message="granularity must be one of: day, week, month.")
    return _ALLOWED_GRANULARITIES[cleaned]


def _to_decimal(val: Any) -> Decimal:
    if val is None:
        return _ZERO
    return Decimal(str(val)).quantize(_TWO_DP)


def _to_warnings(raw: list[dict[str, Any]]) -> list[DataQualityWarning]:
    return [DataQualityWarning(**item) for item in raw]


def get_organization_defaults(
    session: Session,
    *,
    organization_id: uuid.UUID,
) -> tuple[str, int]:
    """Read `default_currency` and `churn_inactivity_days` from live `organizations`."""
    row = (
        session.execute(
            text(
                """
            SELECT default_currency, churn_inactivity_days
            FROM organizations
            WHERE id = :org_id
            """
            ),
            {"org_id": organization_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return "USD", 90
    return str(row["default_currency"]).strip().upper(), int(row["churn_inactivity_days"])


def get_available_currencies(
    session: Session,
    *,
    organization_id: uuid.UUID,
) -> list[str]:
    """Return sorted distinct ISO currency codes present in orders or transactions."""
    rows = (
        session.execute(
            text(
                """
            SELECT DISTINCT currency_code FROM (
                SELECT currency_code FROM orders WHERE organization_id = :org_id
                UNION
                SELECT currency_code FROM transactions WHERE organization_id = :org_id
            ) c
            ORDER BY currency_code
            """
            ),
            {"org_id": organization_id},
        )
        .scalars()
        .all()
    )
    return [str(code).strip().upper() for code in rows]


def _fetch_net_revenue_by_currency(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None,
    end_at: datetime | None,
    currency: str | None,
) -> list[CurrencyMetricValue]:
    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {CUSTOMER_HAS_PAYMENT_CTE},
        {RECONCILED_TX_CTE}
        SELECT
            currency_code,
            SUM(signed_amount)::NUMERIC(18,2) AS net_revenue,
            COUNT(*)::INT AS tx_count
        FROM reconciled_tx
        WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR occurred_at >= :start_at)
          AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR occurred_at <= :end_at)
          AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
        GROUP BY currency_code
        ORDER BY currency_code
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": start_at,
                "end_at": end_at,
                "currency": currency,
            },
        )
        .mappings()
        .all()
    )
    if not rows:
        if currency is not None:
            return [
                CurrencyMetricValue(
                    currency_code=currency,
                    value=None,
                    record_count=0,
                    availability="insufficient_data",
                )
            ]
        return []
    return [
        CurrencyMetricValue(
            currency_code=str(r["currency_code"]).strip().upper(),
            value=_to_decimal(r["net_revenue"]),
            record_count=int(r["tx_count"]),
            availability="available",
        )
        for r in rows
    ]


def get_customer_metrics(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    active_window_days: int = 90,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> CustomerMetricsResponse:
    """Compute canonical customer counts separated clearly from purchasing & active counts."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)
    active_since = as_of - timedelta(days=active_window_days)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        canonical_base AS (
            SELECT
                c.id,
                c.lifecycle_status,
                c.first_seen_at
            FROM customers c
            JOIN (SELECT DISTINCT canonical_customer_id FROM canonical_map) cm
              ON cm.canonical_customer_id = c.id
            WHERE c.organization_id = :org_id
              AND c.lifecycle_status NOT IN ('merged', 'archived')
              AND c.first_seen_at <= :as_of
        ),
        active_ids AS (
            SELECT DISTINCT eo.canonical_customer_id AS cid
            FROM eligible_orders eo
            WHERE eo.ordered_at >= :active_since
              AND eo.ordered_at <= :as_of
              AND (CAST(:currency AS CHAR(3)) IS NULL OR eo.currency_code = :currency)
            UNION
            SELECT DISTINCT cm.canonical_customer_id AS cid
            FROM transactions t
            JOIN canonical_map cm ON cm.source_customer_id = t.customer_id
            WHERE t.organization_id = :org_id
              AND t.status = 'succeeded'
              AND t.transaction_type = 'payment'
              AND t.occurred_at >= :active_since
              AND t.occurred_at <= :as_of
              AND (CAST(:currency AS CHAR(3)) IS NULL OR t.currency_code = :currency)
        ),
        purchasing_ids AS (
            SELECT DISTINCT eo.canonical_customer_id AS cid
            FROM eligible_orders eo
            WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR eo.ordered_at >= :start_at)
              AND eo.ordered_at <= :as_of
              AND (CAST(:currency AS CHAR(3)) IS NULL OR eo.currency_code = :currency)
        )
        SELECT
            (SELECT COUNT(*)::INT FROM canonical_base) AS total_customers,
            (
                SELECT COUNT(*)::INT FROM canonical_base
                WHERE CAST(:start_at AS TIMESTAMPTZ) IS NULL OR first_seen_at >= :start_at
            ) AS new_customers,
            (
                SELECT COUNT(*)::INT FROM canonical_base cb
                JOIN active_ids ai ON ai.cid = cb.id
            ) AS active_customers,
            (
                SELECT COUNT(*)::INT FROM canonical_base cb
                JOIN purchasing_ids pi ON pi.cid = cb.id
            ) AS purchasing_customers,
            (
                SELECT COUNT(*)::INT FROM canonical_base
                WHERE lifecycle_status = 'anonymized'
            ) AS anonymized_customers,
            (
                SELECT COUNT(*)::INT FROM customers
                WHERE organization_id = :org_id AND lifecycle_status = 'merged'
            ) AS merged_stubs_excluded
        """
    )
    row = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": s_utc,
                "end_at": e_utc,
                "as_of": as_of,
                "active_since": active_since,
                "currency": cur,
            },
        )
        .mappings()
        .one()
    )

    total = int(row["total_customers"])
    active = int(row["active_customers"])
    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    return CustomerMetricsResponse(
        availability="available",
        total_customers=total,
        new_customers=int(row["new_customers"]),
        active_customers=active,
        purchasing_customers=int(row["purchasing_customers"]),
        inactive_customers=max(0, total - active),
        anonymized_customers=int(row["anonymized_customers"]),
        merged_stubs_excluded=int(row["merged_stubs_excluded"]),
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            active_window_days=active_window_days,
            currency_filter=cur,
        ),
        activity_definition=(
            f"At least 1 eligible order (net > 0) or succeeded payment within trailing "
            f"{active_window_days} days ending at as_of (commerce activity only)."
        ),
        cx_activity_status="unavailable",
        warnings=dq_warnings,
    )


def get_aov(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> AovResponse:
    """Compute per-currency Average Order Value after pre-aggregated refund/chargeback join."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE}
        SELECT
            currency_code,
            COUNT(*)::INT AS order_count,
            ROUND(SUM(net_order_value) / NULLIF(COUNT(*), 0), 2)::NUMERIC(14,2) AS aov
        FROM eligible_orders
        WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR ordered_at >= :start_at)
          AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR ordered_at <= :end_at)
          AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
        GROUP BY currency_code
        ORDER BY currency_code
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": s_utc,
                "end_at": e_utc,
                "currency": cur,
            },
        )
        .mappings()
        .all()
    )

    by_currency: list[CurrencyMetricValue] = []
    for r in rows:
        cnt = int(r["order_count"])
        by_currency.append(
            CurrencyMetricValue(
                currency_code=str(r["currency_code"]).strip().upper(),
                value=_to_decimal(r["aov"]) if cnt > 0 else None,
                record_count=cnt,
                availability="available" if cnt > 0 else "insufficient_data",
            )
        )
    if not by_currency and cur is not None:
        by_currency.append(
            CurrencyMetricValue(
                currency_code=cur,
                value=None,
                record_count=0,
                availability="insufficient_data",
            )
        )

    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    overall_status: AvailabilityStatus = (
        "available"
        if any(c.availability == "available" for c in by_currency)
        else "insufficient_data"
    )
    return AovResponse(
        availability=overall_status,
        by_currency=by_currency,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["aov"].formula,
        warnings=dq_warnings,
    )


def get_historical_clv(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> ClvResponse:
    """Compute per-currency historical realized CLV (NOT predictive future LTV)."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {CUSTOMER_HAS_PAYMENT_CTE},
        {RECONCILED_TX_CTE}
        SELECT
            currency_code,
            SUM(signed_amount)::NUMERIC(18,2) AS net_revenue,
            COUNT(DISTINCT canonical_customer_id) FILTER (
                WHERE transaction_type = 'payment'
            )::INT AS purchasing_customers
        FROM reconciled_tx
        WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR occurred_at >= :start_at)
          AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR occurred_at <= :end_at)
          AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
        GROUP BY currency_code
        ORDER BY currency_code
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": s_utc,
                "end_at": e_utc,
                "currency": cur,
            },
        )
        .mappings()
        .all()
    )

    by_currency: list[CurrencyMetricValue] = []
    for r in rows:
        buyers = int(r["purchasing_customers"])
        net_rev = _to_decimal(r["net_revenue"])
        if buyers > 0:
            clv_val = (net_rev / Decimal(buyers)).quantize(_TWO_DP)
            avail: AvailabilityStatus = "available"
        else:
            clv_val = None
            avail = "insufficient_data"
        by_currency.append(
            CurrencyMetricValue(
                currency_code=str(r["currency_code"]).strip().upper(),
                value=clv_val,
                record_count=buyers,
                availability=avail,
            )
        )
    if not by_currency and cur is not None:
        by_currency.append(
            CurrencyMetricValue(
                currency_code=cur,
                value=None,
                record_count=0,
                availability="insufficient_data",
            )
        )

    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    overall_status: AvailabilityStatus = (
        "available"
        if any(c.availability == "available" for c in by_currency)
        else "insufficient_data"
    )
    return ClvResponse(
        availability=overall_status,
        by_currency=by_currency,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["historical_clv"].formula,
        warnings=dq_warnings,
    )


def get_repeat_purchase_rate(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> RepeatPurchaseRateResponse:
    """Compute share of purchasing canonical customers with >= 2 eligible orders."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        buyer_counts AS (
            SELECT
                canonical_customer_id,
                COUNT(*)::INT AS order_cnt
            FROM eligible_orders
            WHERE NOT is_unresolved_merge
              AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR ordered_at >= :start_at)
              AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR ordered_at <= :end_at)
              AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
            GROUP BY canonical_customer_id
        )
        SELECT
            COUNT(*)::INT AS purchasing_customers,
            COUNT(*) FILTER (WHERE order_cnt >= 2)::INT AS repeat_customers
        FROM buyer_counts
        """
    )
    row = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": s_utc,
                "end_at": e_utc,
                "currency": cur,
            },
        )
        .mappings()
        .one()
    )

    buyers = int(row["purchasing_customers"])
    repeats = int(row["repeat_customers"])
    if buyers == 0:
        rate: Decimal | None = None
        avail: AvailabilityStatus = "insufficient_data"
    else:
        rate = ((Decimal(repeats) / Decimal(buyers)) * Decimal("100")).quantize(_TWO_DP)
        avail = "available"

    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    return RepeatPurchaseRateResponse(
        availability=avail,
        repeat_purchase_rate_pct=rate,
        repeat_customers=repeats,
        purchasing_customers=buyers,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["repeat_purchase_rate"].formula,
        warnings=dq_warnings,
    )


def get_revenue_trends(
    session: Session,
    *,
    organization_id: uuid.UUID,
    granularity: str = "month",
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> RevenueTrendsResponse:
    """Compute daily/weekly/monthly per-currency revenue trends omitting empty buckets."""
    gran = _validate_granularity(granularity)
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        {CUSTOMER_HAS_PAYMENT_CTE},
        {RECONCILED_TX_CTE},
        tx_series AS (
            SELECT
                date_trunc(:granularity, occurred_at AT TIME ZONE 'UTC') AS period_start,
                currency_code,
                SUM(CASE WHEN signed_amount > 0 THEN signed_amount ELSE 0 END)::NUMERIC(18,2)
                    AS gross_payments,
                SUM(CASE WHEN signed_amount < 0 THEN -signed_amount ELSE 0 END)::NUMERIC(18,2)
                    AS refunds_and_chargebacks,
                SUM(signed_amount)::NUMERIC(18,2) AS net_revenue
            FROM reconciled_tx
            WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR occurred_at >= :start_at)
              AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR occurred_at <= :end_at)
              AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
            GROUP BY 1, 2
        ),
        order_series AS (
            SELECT
                date_trunc(:granularity, ordered_at AT TIME ZONE 'UTC') AS period_start,
                currency_code,
                COUNT(*)::INT AS order_count,
                ROUND(SUM(net_order_value) / NULLIF(COUNT(*), 0), 2)::NUMERIC(14,2) AS aov
            FROM eligible_orders
            WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR ordered_at >= :start_at)
              AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR ordered_at <= :end_at)
              AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
            GROUP BY 1, 2
        )
        SELECT
            COALESCE(t.period_start, o.period_start) AS period_start,
            COALESCE(t.currency_code, o.currency_code) AS currency_code,
            COALESCE(t.gross_payments, 0.00)::NUMERIC(18,2) AS gross_payments,
            COALESCE(t.refunds_and_chargebacks, 0.00)::NUMERIC(18,2) AS refunds_and_chargebacks,
            COALESCE(t.net_revenue, 0.00)::NUMERIC(18,2) AS net_revenue,
            COALESCE(o.order_count, 0)::INT AS order_count,
            o.aov
        FROM tx_series t
        FULL OUTER JOIN order_series o
          ON o.period_start = t.period_start
         AND o.currency_code = t.currency_code
        ORDER BY period_start ASC, currency_code ASC
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "granularity": gran,
                "start_at": s_utc,
                "end_at": e_utc,
                "currency": cur,
            },
        )
        .mappings()
        .all()
    )

    series: list[RevenueTrendPoint] = []
    currencies: set[str] = set()
    for r in rows:
        code = str(r["currency_code"]).strip().upper()
        currencies.add(code)
        p_start = _ensure_utc(r["period_start"])
        assert p_start is not None
        cnt = int(r["order_count"])
        series.append(
            RevenueTrendPoint(
                period_start=p_start,
                currency_code=code,
                gross_payments=_to_decimal(r["gross_payments"]),
                refunds_and_chargebacks=_to_decimal(r["refunds_and_chargebacks"]),
                net_revenue=_to_decimal(r["net_revenue"]),
                order_count=cnt,
                aov=_to_decimal(r["aov"]) if cnt > 0 and r["aov"] is not None else None,
            )
        )

    totals = _fetch_net_revenue_by_currency(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=cur,
    )
    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    avail: AvailabilityStatus = "available" if series else "insufficient_data"
    return RevenueTrendsResponse(
        availability=avail,
        granularity=gran,
        currencies_present=sorted(currencies),
        series=series,
        totals_by_currency=totals,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            granularity=gran,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["net_revenue"].formula,
        warnings=dq_warnings,
    )


def get_cohort_retention(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    max_months: int = 12,
    warnings: list[DataQualityWarning] | None = None,
) -> CohortRetentionResponse:
    """Compute monthly UTC acquisition cohort retention matrix using eligible orders."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        scoped_orders AS (
            SELECT
                canonical_customer_id,
                date_trunc('month', ordered_at AT TIME ZONE 'UTC') AS order_month
            FROM eligible_orders
            WHERE NOT is_unresolved_merge
              AND ordered_at <= :as_of
              AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
        ),
        cohorts AS (
            SELECT
                canonical_customer_id,
                MIN(order_month) AS cohort_month
            FROM scoped_orders
            GROUP BY canonical_customer_id
        ),
        filtered_cohorts AS (
            SELECT canonical_customer_id, cohort_month
            FROM cohorts
            WHERE (CAST(:start_at AS TIMESTAMPTZ) IS NULL
                   OR cohort_month >= date_trunc('month', :start_at AT TIME ZONE 'UTC'))
              AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL
                   OR cohort_month <= date_trunc('month', :end_at AT TIME ZONE 'UTC'))
        ),
        cohort_sizes AS (
            SELECT cohort_month, COUNT(*)::INT AS cohort_size
            FROM filtered_cohorts
            GROUP BY cohort_month
        ),
        activity AS (
            SELECT DISTINCT
                fc.cohort_month,
                (
                    (EXTRACT(YEAR FROM so.order_month)::INT
                     - EXTRACT(YEAR FROM fc.cohort_month)::INT) * 12
                    + (EXTRACT(MONTH FROM so.order_month)::INT
                       - EXTRACT(MONTH FROM fc.cohort_month)::INT)
                ) AS month_offset,
                so.order_month AS activity_month,
                fc.canonical_customer_id
            FROM filtered_cohorts fc
            JOIN scoped_orders so
              ON so.canonical_customer_id = fc.canonical_customer_id
            WHERE so.order_month >= fc.cohort_month
        )
        SELECT
            cs.cohort_month,
            cs.cohort_size,
            a.month_offset,
            a.activity_month,
            COUNT(DISTINCT a.canonical_customer_id)::INT AS active_customers,
            (a.activity_month >= date_trunc('month', :as_of AT TIME ZONE 'UTC')) AS is_partial
        FROM cohort_sizes cs
        JOIN activity a
          ON a.cohort_month = cs.cohort_month
        WHERE a.month_offset >= 0 AND a.month_offset <= :max_months
        GROUP BY cs.cohort_month, cs.cohort_size, a.month_offset, a.activity_month
        ORDER BY cs.cohort_month ASC, a.month_offset ASC
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "start_at": s_utc,
                "end_at": e_utc,
                "as_of": as_of,
                "currency": cur,
                "max_months": max_months,
            },
        )
        .mappings()
        .all()
    )

    grouped: dict[datetime, tuple[int, list[CohortRetentionCell]]] = {}
    for r in rows:
        c_month = _ensure_utc(r["cohort_month"])
        assert c_month is not None
        size = int(r["cohort_size"])
        active = int(r["active_customers"])
        pct = (
            ((Decimal(active) / Decimal(size)) * Decimal("100")).quantize(_TWO_DP)
            if size > 0
            else None
        )
        cell = CohortRetentionCell(
            month_offset=int(r["month_offset"]),
            active_customers=active,
            retention_rate_pct=pct,
            is_partial=bool(r["is_partial"]),
        )
        if c_month not in grouped:
            grouped[c_month] = (size, [cell])
        else:
            grouped[c_month][1].append(cell)

    cohort_rows = [
        CohortRetentionRow(cohort_month=cm, cohort_size=sz, periods=cells)
        for cm, (sz, cells) in sorted(grouped.items(), key=lambda x: x[0])
    ]
    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                start_at=s_utc,
                end_at=e_utc,
                currency=cur,
            )
        )
    )
    return CohortRetentionResponse(
        availability="available" if cohort_rows else "insufficient_data",
        cohorts=cohort_rows,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["cohort_retention"].formula,
        warnings=dq_warnings,
    )


def get_descriptive_churn(
    session: Session,
    *,
    organization_id: uuid.UUID,
    as_of: datetime | None = None,
    inactivity_days: int | None = None,
    currency: str | None = None,
    warnings: list[DataQualityWarning] | None = None,
) -> ChurnResponse:
    """Compute descriptive inactivity churn using `organizations.churn_inactivity_days` default."""
    _, _, effective_as_of = _validate_window(None, as_of)
    cur = _normalize_currency(currency)
    _, default_days = get_organization_defaults(session, organization_id=organization_id)
    window_days = inactivity_days if inactivity_days is not None else default_days
    if window_days <= 0 or window_days > 3650:
        raise ValidationAppError(message="inactivity_days must be between 1 and 3650.")
    cutoff = effective_as_of - timedelta(days=window_days)

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        canonical_base AS (
            SELECT c.id
            FROM customers c
            JOIN (SELECT DISTINCT canonical_customer_id FROM canonical_map) cm
              ON cm.canonical_customer_id = c.id
            WHERE c.organization_id = :org_id
              AND c.lifecycle_status NOT IN ('merged', 'archived')
              AND c.first_seen_at <= :as_of
        ),
        order_bounds AS (
            SELECT
                canonical_customer_id,
                MIN(ordered_at) AS first_order_at,
                MAX(ordered_at) AS last_order_at
            FROM eligible_orders
            WHERE ordered_at <= :as_of
              AND (CAST(:currency AS CHAR(3)) IS NULL OR currency_code = :currency)
            GROUP BY canonical_customer_id
        ),
        classified AS (
            SELECT
                cb.id,
                ob.first_order_at,
                ob.last_order_at
            FROM canonical_base cb
            LEFT JOIN order_bounds ob ON ob.canonical_customer_id = cb.id
        )
        SELECT
            COUNT(*) FILTER (WHERE first_order_at IS NOT NULL AND first_order_at <= :cutoff)::INT
                AS eligible_prior_buyers,
            COUNT(*) FILTER (
                WHERE first_order_at IS NOT NULL
                  AND first_order_at <= :cutoff
                  AND last_order_at <= :cutoff
            )::INT AS churned_customers,
            COUNT(*) FILTER (WHERE first_order_at > :cutoff)::INT AS newly_acquired_excluded,
            COUNT(*) FILTER (WHERE first_order_at IS NULL)::INT AS unknown_activity_customers
        FROM classified
        """
    )
    row = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "as_of": effective_as_of,
                "cutoff": cutoff,
                "currency": cur,
            },
        )
        .mappings()
        .one()
    )

    prior = int(row["eligible_prior_buyers"])
    churned = int(row["churned_customers"])
    if prior == 0:
        rate: Decimal | None = None
        avail: AvailabilityStatus = "insufficient_data"
    else:
        rate = ((Decimal(churned) / Decimal(prior)) * Decimal("100")).quantize(_TWO_DP)
        avail = "available"

    dq_warnings = (
        warnings
        if warnings is not None
        else _to_warnings(
            collect_data_quality_warnings(
                session,
                organization_id=organization_id,
                end_at=effective_as_of,
                currency=cur,
            )
        )
    )
    return ChurnResponse(
        availability=avail,
        churn_rate_pct=rate,
        churned_customers=churned,
        eligible_prior_buyers=prior,
        newly_acquired_excluded=int(row["newly_acquired_excluded"]),
        unknown_activity_customers=int(row["unknown_activity_customers"]),
        churn_inactivity_days=window_days,
        reporting_period=ReportingPeriod(
            as_of=effective_as_of,
            churn_inactivity_days=window_days,
            currency_filter=cur,
        ),
        definition=METRIC_REGISTRY["descriptive_churn"].formula,
        warnings=dq_warnings,
    )


def _compute_scored_rfm(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None,
    end_at: datetime | None,
    currency: str | None,
) -> tuple[str, list[Any], dict[str, str], datetime, list[DataQualityWarning]]:
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)
    default_currency, _ = get_organization_defaults(session, organization_id=organization_id)
    target_currency = cur or default_currency

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE}
        SELECT
            c.id AS customer_id,
            c.full_name,
            c.primary_email,
            GREATEST(
                0,
                FLOOR(EXTRACT(EPOCH FROM (:as_of - MAX(eo.ordered_at))) / 86400.0)
            )::INT AS recency_days,
            COUNT(*)::INT AS frequency,
            SUM(eo.net_order_value)::NUMERIC(14,2) AS monetary
        FROM eligible_orders eo
        JOIN customers c
          ON c.id = eo.canonical_customer_id
         AND c.organization_id = :org_id
        WHERE c.lifecycle_status NOT IN ('merged', 'archived')
          AND eo.currency_code = :target_currency
          AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR eo.ordered_at >= :start_at)
          AND eo.ordered_at <= :as_of
        GROUP BY c.id, c.full_name, c.primary_email
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "org_id": organization_id,
                "target_currency": target_currency,
                "start_at": s_utc,
                "end_at": e_utc,
                "as_of": as_of,
            },
        )
        .mappings()
        .all()
    )

    raw_rows = [
        RfmRawRow(
            customer_id=r["customer_id"],
            full_name=r["full_name"],
            primary_email=r["primary_email"],
            recency_days=int(r["recency_days"]),
            frequency=int(r["frequency"]),
            monetary=_to_decimal(r["monetary"]),
        )
        for r in rows
    ]
    scored, methods = score_rfm_rows(raw_rows, currency_code=target_currency)
    dq_warnings = _to_warnings(
        collect_data_quality_warnings(
            session,
            organization_id=organization_id,
            start_at=s_utc,
            end_at=e_utc,
            currency=target_currency,
        )
    )
    return target_currency, scored, dict(methods), as_of, dq_warnings


def get_rfm(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    segment: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> RfmResponse:
    """Compute paginated single-currency RFM scores and segment assignments."""
    s_utc, e_utc, _ = _validate_window(start_at, end_at)
    target_currency, scored, methods, as_of, dq_warnings = _compute_scored_rfm(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=currency,
    )
    filtered = (
        [r for r in scored if r.segment.lower() == segment.strip().lower()]
        if segment and segment.strip()
        else scored
    )
    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    page_rows = filtered[offset : offset + page_size]

    items = [
        RfmCustomerItem(
            customer_id=r.customer_id,
            full_name=r.full_name,
            primary_email=r.primary_email,
            currency_code=r.currency_code,
            recency_days=r.recency_days,
            frequency=r.frequency,
            monetary=r.monetary,
            r_score=r.r_score,
            f_score=r.f_score,
            m_score=r.m_score,
            rfm_code=r.rfm_code,
            segment=r.segment,
        )
        for r in page_rows
    ]
    return RfmResponse(
        availability="available" if scored else "insufficient_data",
        currency_code=target_currency,
        scoring_methods=methods,
        total_scored_customers=total,
        items=items,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=target_currency,
        ),
        definition=METRIC_REGISTRY["rfm_segmentation"].formula,
        warnings=dq_warnings,
    )


def get_rfm_segments(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
) -> RfmSegmentsResponse:
    """Aggregate single-currency RFM customer counts and monetary totals by segment."""
    s_utc, e_utc, _ = _validate_window(start_at, end_at)
    target_currency, scored, methods, as_of, dq_warnings = _compute_scored_rfm(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=currency,
    )
    total = len(scored)
    buckets: dict[str, tuple[int, Decimal]] = {name: (0, _ZERO) for name in _SEGMENT_ORDER}
    for row in scored:
        cnt, money = buckets.get(row.segment, (0, _ZERO))
        buckets[row.segment] = (cnt + 1, money + row.monetary)

    summaries: list[RfmSegmentSummary] = []
    for name in _SEGMENT_ORDER:
        cnt, money = buckets[name]
        if cnt == 0:
            continue
        share = ((Decimal(cnt) / Decimal(total)) * Decimal("100")).quantize(_TWO_DP)
        summaries.append(
            RfmSegmentSummary(
                segment=name,
                customer_count=cnt,
                total_monetary=money.quantize(_TWO_DP),
                share_pct=share,
                rule=RFM_SEGMENT_RULES[name],
            )
        )

    return RfmSegmentsResponse(
        availability="available" if total > 0 else "insufficient_data",
        currency_code=target_currency,
        scoring_methods=methods,
        total_scored_customers=total,
        segments=summaries,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            currency_filter=target_currency,
        ),
        definition=METRIC_REGISTRY["rfm_segmentation"].formula,
        warnings=dq_warnings,
    )


def get_analytics_overview(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
    active_window_days: int = 90,
    inactivity_days: int | None = None,
) -> AnalyticsOverviewResponse:
    """Return a unified overview combining all Phase 6 KPIs, currencies, and DQ warnings."""
    s_utc, e_utc, as_of = _validate_window(start_at, end_at)
    cur = _normalize_currency(currency)
    default_currency, default_churn_days = get_organization_defaults(
        session, organization_id=organization_id
    )
    available_currencies = get_available_currencies(session, organization_id=organization_id)
    shared_warnings = _to_warnings(
        collect_data_quality_warnings(
            session,
            organization_id=organization_id,
            start_at=s_utc,
            end_at=e_utc,
            currency=cur,
        )
    )
    customers = get_customer_metrics(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        active_window_days=active_window_days,
        currency=cur,
        warnings=shared_warnings,
    )
    net_rev = _fetch_net_revenue_by_currency(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=cur,
    )
    aov = get_aov(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=cur,
        warnings=shared_warnings,
    )
    clv = get_historical_clv(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=cur,
        warnings=shared_warnings,
    )
    rpr = get_repeat_purchase_rate(
        session,
        organization_id=organization_id,
        start_at=s_utc,
        end_at=e_utc,
        currency=cur,
        warnings=shared_warnings,
    )
    churn = get_descriptive_churn(
        session,
        organization_id=organization_id,
        as_of=as_of,
        inactivity_days=inactivity_days if inactivity_days is not None else default_churn_days,
        currency=cur,
        warnings=shared_warnings,
    )
    return AnalyticsOverviewResponse(
        default_currency=default_currency,
        available_currencies=available_currencies,
        customers=customers,
        net_revenue_by_currency=net_rev,
        aov_by_currency=aov.by_currency,
        clv_by_currency=clv.by_currency,
        repeat_purchase_rate=rpr,
        churn=churn,
        reporting_period=ReportingPeriod(
            start_at=s_utc,
            end_at=e_utc,
            as_of=as_of,
            active_window_days=active_window_days,
            churn_inactivity_days=churn.churn_inactivity_days,
            currency_filter=cur,
        ),
        warnings=shared_warnings,
        unavailable_capabilities=UNAVAILABLE_CAPABILITIES,
    )


def list_metric_definitions() -> list[dict[str, Any]]:
    """Expose the centralized metric definition registry as JSON-serializable dicts."""
    return [
        {
            "key": d.key,
            "name": d.name,
            "business_meaning": d.business_meaning,
            "formula": d.formula,
            "sources": list(d.sources),
            "included": d.included,
            "excluded": d.excluded,
            "currency_rule": d.currency_rule,
            "limitations": d.limitations,
        }
        for d in METRIC_REGISTRY.values()
    ]
