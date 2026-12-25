"""Tenant-isolated FastAPI analytics router enforcing `Permission.ANALYTICS_READ`."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.schemas.analytics import (
    AnalyticsOverviewResponse,
    AovResponse,
    ChurnResponse,
    ClvResponse,
    CohortRetentionResponse,
    CustomerMetricsResponse,
    RepeatPurchaseRateResponse,
    RevenueTrendsResponse,
    RfmResponse,
    RfmSegmentsResponse,
)
from app.analytics.services.analytics_service import (
    get_analytics_overview,
    get_aov,
    get_cohort_retention,
    get_customer_metrics,
    get_descriptive_churn,
    get_historical_clv,
    get_repeat_purchase_rate,
    get_revenue_trends,
    get_rfm,
    get_rfm_segments,
    list_metric_definitions,
)
from app.api.dependencies import get_active_org_principal
from app.core.permissions import Permission
from app.db.session import get_db
from app.services.authorization import TenantPrincipal, require_permission

analytics_router = APIRouter(prefix="/analytics", tags=["Analytics"])


def _require_analytics_reader(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
) -> TenantPrincipal:
    require_permission(principal, Permission.ANALYTICS_READ)
    return principal


@analytics_router.get(
    "/definitions",
    summary="List canonical metric definitions, formulas, and limitations",
)
def get_definitions(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
) -> dict[str, Any]:
    _ = principal
    return {"definitions": list_metric_definitions()}


@analytics_router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="Unified customer analytics overview for the active organization",
)
def get_overview(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
    active_window_days: Annotated[int, Query(ge=1, le=3650)] = 90,
    inactivity_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
) -> AnalyticsOverviewResponse:
    return get_analytics_overview(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
        active_window_days=active_window_days,
        inactivity_days=inactivity_days,
    )


@analytics_router.get(
    "/customers",
    response_model=CustomerMetricsResponse,
    summary="Canonical customer population and commerce activity metrics",
)
def get_customers_analytics(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
    active_window_days: Annotated[int, Query(ge=1, le=3650)] = 90,
) -> CustomerMetricsResponse:
    return get_customer_metrics(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        active_window_days=active_window_days,
        currency=currency,
    )


@analytics_router.get(
    "/revenue",
    response_model=RevenueTrendsResponse,
    summary="Per-currency revenue and eligible order trends (day/week/month)",
)
def get_revenue(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    granularity: Annotated[str, Query(max_length=16)] = "month",
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> RevenueTrendsResponse:
    return get_revenue_trends(
        db,
        organization_id=principal.organization_id,
        granularity=granularity,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )


@analytics_router.get(
    "/orders",
    response_model=RevenueTrendsResponse,
    summary="Alias exposing eligible order count and AOV trends by period and currency",
)
def get_orders_trends(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    granularity: Annotated[str, Query(max_length=16)] = "month",
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> RevenueTrendsResponse:
    return get_revenue_trends(
        db,
        organization_id=principal.organization_id,
        granularity=granularity,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )


@analytics_router.get(
    "/aov",
    response_model=AovResponse,
    summary="Per-currency Average Order Value (AOV) across eligible orders",
)
def get_aov_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> AovResponse:
    return get_aov(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )


@analytics_router.get(
    "/clv",
    response_model=ClvResponse,
    summary="Per-currency Historical Realized CLV (not predictive LTV)",
)
def get_clv_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> ClvResponse:
    return get_historical_clv(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )


@analytics_router.get(
    "/repeat-purchase-rate",
    response_model=RepeatPurchaseRateResponse,
    summary="Repeat purchase rate among canonical purchasing customers",
)
def get_rpr_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> RepeatPurchaseRateResponse:
    return get_repeat_purchase_rate(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )


@analytics_router.get(
    "/retention",
    response_model=CohortRetentionResponse,
    summary="Monthly UTC cohort retention matrix based on first eligible order",
)
def get_retention_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
    max_months: Annotated[int, Query(ge=1, le=36)] = 12,
) -> CohortRetentionResponse:
    return get_cohort_retention(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
        max_months=max_months,
    )


@analytics_router.get(
    "/churn",
    response_model=ChurnResponse,
    summary="Descriptive inactivity churn analysis (not predictive ML)",
)
def get_churn_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    as_of: Annotated[datetime | None, Query()] = None,
    inactivity_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> ChurnResponse:
    return get_descriptive_churn(
        db,
        organization_id=principal.organization_id,
        as_of=as_of,
        inactivity_days=inactivity_days,
        currency=currency,
    )


@analytics_router.get(
    "/rfm",
    response_model=RfmResponse,
    summary="Paginated deterministic single-currency RFM scoring table",
)
def get_rfm_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
    segment: Annotated[str | None, Query(max_length=50)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> RfmResponse:
    return get_rfm(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
        segment=segment,
        page=page,
        page_size=page_size,
    )


@analytics_router.get(
    "/rfm/segments",
    response_model=RfmSegmentsResponse,
    summary="Single-currency RFM segment distribution and rule definitions",
)
def get_rfm_segments_endpoint(
    principal: Annotated[TenantPrincipal, Depends(_require_analytics_reader)],
    db: Annotated[Session, Depends(get_db)],
    start_at: Annotated[datetime | None, Query()] = None,
    end_at: Annotated[datetime | None, Query()] = None,
    currency: Annotated[str | None, Query(max_length=10)] = None,
) -> RfmSegmentsResponse:
    return get_rfm_segments(
        db,
        organization_id=principal.organization_id,
        start_at=start_at,
        end_at=end_at,
        currency=currency,
    )
