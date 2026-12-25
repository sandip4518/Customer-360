"""Golden unit tests for Phase 6 RFM scoring and metric definition registry."""

from __future__ import annotations

import uuid
from decimal import Decimal

from app.analytics.metrics.registry import METRIC_REGISTRY
from app.analytics.utils.rfm import RfmRawRow, classify_rfm_segment, score_rfm_rows


def _row(idx: int, recency: int, freq: int, monetary: str) -> RfmRawRow:
    return RfmRawRow(
        customer_id=uuid.UUID(int=idx),
        full_name=f"Customer {idx}",
        primary_email=f"c{idx}@example.test",
        recency_days=recency,
        frequency=freq,
        monetary=Decimal(monetary),
    )


def test_metric_registry_has_all_core_metrics_with_complete_metadata() -> None:
    expected = {
        "total_customers",
        "new_customers",
        "active_customers",
        "net_revenue",
        "aov",
        "historical_clv",
        "repeat_purchase_rate",
        "cohort_retention",
        "descriptive_churn",
        "rfm_segmentation",
    }
    assert expected.issubset(METRIC_REGISTRY.keys())
    for key, metric in METRIC_REGISTRY.items():
        assert metric.key == key
        assert metric.name
        assert metric.business_meaning
        assert metric.formula
        assert metric.sources
        assert metric.included
        assert metric.excluded
        assert metric.currency_rule
        assert metric.limitations


def test_rfm_all_tied_returns_neutral_score_3() -> None:
    rows = [_row(1, 30, 2, "100.00"), _row(2, 30, 2, "100.00"), _row(3, 30, 2, "100.00")]
    scored, methods = score_rfm_rows(rows, currency_code="USD")
    assert methods == {
        "recency": "small_dataset_minmax_fallback",
        "frequency": "small_dataset_minmax_fallback",
        "monetary": "small_dataset_minmax_fallback",
    }
    assert all(s.r_score == 3 and s.f_score == 3 and s.m_score == 3 for s in scored)
    assert all(s.rfm_code == "333" for s in scored)
    assert all(s.segment == "Potential Loyalists" for s in scored)


def test_rfm_small_dataset_minmax_fallback_and_tie_equality() -> None:
    rows = [
        _row(1, 10, 5, "500.00"),
        _row(2, 50, 1, "100.00"),
        _row(3, 50, 1, "100.00"),
    ]
    scored, methods = score_rfm_rows(rows, currency_code="INR")
    assert methods["monetary"] == "small_dataset_minmax_fallback"
    by_id = {s.customer_id: s for s in scored}
    assert by_id[uuid.UUID(int=1)].r_score == 5
    assert by_id[uuid.UUID(int=1)].f_score == 5
    assert by_id[uuid.UUID(int=1)].m_score == 5
    assert by_id[uuid.UUID(int=1)].segment == "Champions"
    # Tied low customers receive identical scores.
    assert by_id[uuid.UUID(int=2)].r_score == 1
    assert by_id[uuid.UUID(int=3)].r_score == 1
    assert by_id[uuid.UUID(int=2)].m_score == 1
    assert by_id[uuid.UUID(int=3)].m_score == 1
    assert by_id[uuid.UUID(int=2)].currency_code == "INR"


def test_rfm_percentile_rank_with_5_or_more_distinct_values_and_ties() -> None:
    rows = [
        _row(1, 5, 10, "1000.00"),
        _row(2, 15, 7, "700.00"),
        _row(3, 30, 4, "400.00"),
        _row(4, 30, 4, "400.00"),  # tied with #3
        _row(5, 60, 2, "200.00"),
        _row(6, 90, 1, "50.00"),
    ]
    scored, methods = score_rfm_rows(rows, currency_code="USD")
    assert methods == {
        "recency": "percentile_tied",
        "frequency": "percentile_tied",
        "monetary": "percentile_tied",
    }
    by_id = {s.customer_id: s for s in scored}
    # Tied rows #3 and #4 must share exact R, F, M scores and segment.
    assert by_id[uuid.UUID(int=3)].rfm_code == by_id[uuid.UUID(int=4)].rfm_code
    assert by_id[uuid.UUID(int=3)].segment == by_id[uuid.UUID(int=4)].segment
    # Best customer gets 555, worst gets 111.
    assert by_id[uuid.UUID(int=1)].rfm_code == "555"
    assert by_id[uuid.UUID(int=6)].rfm_code == "111"
    # Sorted descending by monetary.
    assert [s.customer_id for s in scored[:2]] == [uuid.UUID(int=1), uuid.UUID(int=2)]


def test_rfm_empty_input() -> None:
    scored, methods = score_rfm_rows([], currency_code="USD")
    assert scored == []
    assert "monetary" in methods


def test_classify_rfm_segment_covers_all_seven_rules() -> None:
    assert classify_rfm_segment(5, 5, 5) == "Champions"
    assert classify_rfm_segment(3, 4, 3) == "Loyal Customers"
    assert classify_rfm_segment(4, 1, 2) == "New Customers"
    assert classify_rfm_segment(3, 2, 2) == "Potential Loyalists"
    assert classify_rfm_segment(2, 4, 4) == "At Risk"
    assert classify_rfm_segment(1, 1, 1) == "Hibernating"
    assert classify_rfm_segment(3, 1, 3) == "Needs Attention"
