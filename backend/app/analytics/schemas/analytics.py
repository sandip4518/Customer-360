"""Pydantic v2 response schemas for Phase 6 analytics endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

AvailabilityStatus = Literal["available", "insufficient_data", "unavailable"]


class DataQualityWarning(BaseModel):
    code: str
    count: int
    message: str


class ReportingPeriod(BaseModel):
    start_at: datetime | None = None
    end_at: datetime | None = None
    as_of: datetime | None = None
    active_window_days: int | None = None
    churn_inactivity_days: int | None = None
    granularity: str | None = None
    currency_filter: str | None = None


class CurrencyMetricValue(BaseModel):
    currency_code: str
    value: Decimal | None
    record_count: int
    availability: AvailabilityStatus


class CustomerMetricsResponse(BaseModel):
    availability: AvailabilityStatus
    total_customers: int
    new_customers: int
    active_customers: int
    purchasing_customers: int
    inactive_customers: int
    anonymized_customers: int
    merged_stubs_excluded: int
    reporting_period: ReportingPeriod
    activity_definition: str
    cx_activity_status: AvailabilityStatus = "unavailable"
    warnings: list[DataQualityWarning]


class AovResponse(BaseModel):
    availability: AvailabilityStatus
    by_currency: list[CurrencyMetricValue]
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class ClvResponse(BaseModel):
    availability: AvailabilityStatus
    label: str = "Historical Realized CLV (not predictive)"
    by_currency: list[CurrencyMetricValue]
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class RepeatPurchaseRateResponse(BaseModel):
    availability: AvailabilityStatus
    repeat_purchase_rate_pct: Decimal | None
    repeat_customers: int
    purchasing_customers: int
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class RevenueTrendPoint(BaseModel):
    period_start: datetime
    currency_code: str
    gross_payments: Decimal
    refunds_and_chargebacks: Decimal
    net_revenue: Decimal
    order_count: int
    aov: Decimal | None


class RevenueTrendsResponse(BaseModel):
    availability: AvailabilityStatus
    granularity: Literal["day", "week", "month"]
    currencies_present: list[str]
    series: list[RevenueTrendPoint]
    totals_by_currency: list[CurrencyMetricValue]
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class CohortRetentionCell(BaseModel):
    month_offset: int
    active_customers: int
    retention_rate_pct: Decimal | None
    is_partial: bool


class CohortRetentionRow(BaseModel):
    cohort_month: datetime
    cohort_size: int
    periods: list[CohortRetentionCell]


class CohortRetentionResponse(BaseModel):
    availability: AvailabilityStatus
    cohorts: list[CohortRetentionRow]
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class ChurnResponse(BaseModel):
    availability: AvailabilityStatus
    label: str = "Descriptive Inactivity Churn (not predictive)"
    churn_rate_pct: Decimal | None
    churned_customers: int
    eligible_prior_buyers: int
    newly_acquired_excluded: int
    unknown_activity_customers: int
    churn_inactivity_days: int
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class RfmCustomerItem(BaseModel):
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


class RfmSegmentSummary(BaseModel):
    segment: str
    customer_count: int
    total_monetary: Decimal
    share_pct: Decimal
    rule: str


class RfmResponse(BaseModel):
    availability: AvailabilityStatus
    currency_code: str
    scoring_methods: dict[str, str]
    total_scored_customers: int
    items: list[RfmCustomerItem]
    page: int
    page_size: int
    total_pages: int
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class RfmSegmentsResponse(BaseModel):
    availability: AvailabilityStatus
    currency_code: str
    scoring_methods: dict[str, str]
    total_scored_customers: int
    segments: list[RfmSegmentSummary]
    reporting_period: ReportingPeriod
    definition: str
    warnings: list[DataQualityWarning]


class AnalyticsOverviewResponse(BaseModel):
    default_currency: str
    available_currencies: list[str]
    customers: CustomerMetricsResponse
    net_revenue_by_currency: list[CurrencyMetricValue]
    aov_by_currency: list[CurrencyMetricValue]
    clv_by_currency: list[CurrencyMetricValue]
    repeat_purchase_rate: RepeatPurchaseRateResponse
    churn: ChurnResponse
    reporting_period: ReportingPeriod
    warnings: list[DataQualityWarning]
    unavailable_capabilities: list[dict[str, Any]]
