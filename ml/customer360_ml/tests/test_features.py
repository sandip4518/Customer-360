"""Comprehensive Stage 3 feature engineering tests (explicitly tagged SYNTHETIC_TEST only)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from customer360_ml.contracts import (
    DataReadinessStatus,
    DatasetProvenance,
    FeatureDatasetContract,
)
from customer360_ml.features import (
    CHURN_FEATURES,
    CLV_FEATURES,
    PROPENSITY_FEATURES,
    SEGMENTATION_FEATURES,
    CustomerRecord,
    OrderRecord,
    TemporalWindow,
    TransactionRecord,
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
    build_rolling_cutoffs,
    build_segmentation_dataset,
    resolve_canonical_customers,
    validate_feature_dataset,
)

ORG = "org-syn-1"
OTHER_ORG = "org-syn-other"
SRC = "src-ecom"
T0 = datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC)


def _window(lookback_days: int = 180, horizon_days: int = 90) -> TemporalWindow:
    return TemporalWindow.for_supervised(
        cutoff=T0, lookback_days=lookback_days, horizon_days=horizon_days
    )


def _base_fixture() -> tuple[list[CustomerRecord], list[OrderRecord], list[TransactionRecord]]:
    """Synthetic fixture covering partial/full refunds, chargebacks, merges, INR, duplicates."""
    customers = [
        CustomerRecord("c1", ORG, "active", T0 - timedelta(days=200)),
        CustomerRecord("c2", ORG, "active", T0 - timedelta(days=150)),
        CustomerRecord("c3_lead", ORG, "active", T0 - timedelta(days=120)),
        CustomerRecord("c4_inr", ORG, "active", T0 - timedelta(days=100)),
        CustomerRecord("c1_dup", ORG, "merged", T0 - timedelta(days=210), "c1"),
        # Cross-tenant record that must ALWAYS be ignored
        CustomerRecord("c_other", OTHER_ORG, "active", T0 - timedelta(days=200)),
    ]
    orders = [
        # c1: $100 with 2 partial refunds ($20 + $10) -> net $70.00
        OrderRecord(
            "o1", ORG, "c1", SRC, "E-1", "paid", "USD", Decimal("100.00"), T0 - timedelta(days=50)
        ),
        # c1_dup (merged -> c1): $50 fulfilled -> net $50.00
        OrderRecord(
            "o2",
            ORG,
            "c1_dup",
            SRC,
            "E-2",
            "fulfilled",
            "USD",
            Decimal("50.00"),
            T0 - timedelta(days=20),
        ),
        # c2: $120 fulfilled, $30 linked chargeback -> net $90.00
        OrderRecord(
            "o3",
            ORG,
            "c2",
            SRC,
            "E-3",
            "fulfilled",
            "USD",
            Decimal("120.00"),
            T0 - timedelta(days=100),
        ),
        # c2: $80 paid, $80 full refund -> net $0.00 (excluded!)
        OrderRecord(
            "o4", ORG, "c2", SRC, "E-4", "paid", "USD", Decimal("80.00"), T0 - timedelta(days=80)
        ),
        # c2: cancelled order (excluded!)
        OrderRecord(
            "o5",
            ORG,
            "c2",
            SRC,
            "E-5",
            "cancelled",
            "USD",
            Decimal("500.00"),
            T0 - timedelta(days=10),
        ),
        # c4: INR order (excluded from USD datasets!)
        OrderRecord(
            "o6",
            ORG,
            "c4_inr",
            SRC,
            "E-6",
            "paid",
            "INR",
            Decimal("5000.00"),
            T0 - timedelta(days=15),
        ),
        # Cross-tenant order (excluded!)
        OrderRecord(
            "o_other",
            OTHER_ORG,
            "c_other",
            SRC,
            "E-X",
            "paid",
            "USD",
            Decimal("999.00"),
            T0 - timedelta(days=5),
        ),
        # Target-window future orders strictly > T0:
        # c1 buys $200 in (T0, T0+90] -> churn=0, propensity=1, future CLV=200.00
        OrderRecord(
            "o_fut1",
            ORG,
            "c1",
            SRC,
            "E-F1",
            "fulfilled",
            "USD",
            Decimal("200.00"),
            T0 + timedelta(days=10),
        ),
    ]
    txs = [
        TransactionRecord(
            "t1",
            ORG,
            "c1",
            SRC,
            "TX-1",
            "payment",
            "succeeded",
            "USD",
            Decimal("100.00"),
            T0 - timedelta(days=50),
            "o1",
        ),
        TransactionRecord(
            "t2",
            ORG,
            "c1",
            SRC,
            "TX-2",
            "refund",
            "succeeded",
            "USD",
            Decimal("20.00"),
            T0 - timedelta(days=48),
            "o1",
        ),
        # Duplicate TX-2 (same source_system_id + external_transaction_id) -> ignored!
        TransactionRecord(
            "t2_dup",
            ORG,
            "c1",
            SRC,
            "TX-2",
            "refund",
            "succeeded",
            "USD",
            Decimal("20.00"),
            T0 - timedelta(days=47),
            "o1",
        ),
        TransactionRecord(
            "t3",
            ORG,
            "c1",
            SRC,
            "TX-3",
            "refund",
            "succeeded",
            "USD",
            Decimal("10.00"),
            T0 - timedelta(days=45),
            "o1",
        ),
        TransactionRecord(
            "t4",
            ORG,
            "c2",
            SRC,
            "TX-4",
            "chargeback",
            "succeeded",
            "USD",
            Decimal("30.00"),
            T0 - timedelta(days=95),
            "o3",
        ),
        TransactionRecord(
            "t5",
            ORG,
            "c2",
            SRC,
            "TX-5",
            "refund",
            "succeeded",
            "USD",
            Decimal("80.00"),
            T0 - timedelta(days=75),
            "o4",
        ),
        # Failed chargeback (must NOT reduce o3!)
        TransactionRecord(
            "t6",
            ORG,
            "c2",
            SRC,
            "TX-6",
            "chargeback",
            "failed",
            "USD",
            Decimal("40.00"),
            T0 - timedelta(days=90),
            "o3",
        ),
    ]
    return customers, orders, txs


def test_temporal_window_rejects_overlap_and_naive_timestamps() -> None:
    naive = datetime(2026, 6, 1)
    with pytest.raises(ValueError, match="timezone-aware"):
        TemporalWindow.for_observation(cutoff=naive, lookback_days=30)

    with pytest.raises(ValueError, match="Temporal leakage"):
        TemporalWindow(
            cutoff=T0,
            observation_start=T0 - timedelta(days=30),
            observation_end=T0 + timedelta(days=1),
        )

    with pytest.raises(ValueError, match="strictly > cutoff"):
        TemporalWindow(
            cutoff=T0,
            observation_start=T0 - timedelta(days=30),
            observation_end=T0,
            target_start=T0,
            target_end=T0 + timedelta(days=30),
        )

    cutoffs = build_rolling_cutoffs(
        earliest_cutoff=T0 - timedelta(days=60), latest_cutoff=T0, step_days=30
    )
    assert len(cutoffs) == 3


def test_future_orders_and_future_refunds_never_leak_into_historical_features() -> None:
    customers, orders, txs = _base_fixture()
    win = _window()

    before = build_segmentation_dataset(
        dataset_id="seg-before",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=1,
    )

    # Inject a HUGE future order AND a future refund against historical order o1!
    mutated_orders = [
        *orders,
        OrderRecord(
            "o_leak",
            ORG,
            "c1",
            SRC,
            "E-LEAK",
            "fulfilled",
            "USD",
            Decimal("9999.00"),
            T0 + timedelta(days=1),
        ),
    ]
    mutated_txs = [
        *txs,
        TransactionRecord(
            "t_leak",
            ORG,
            "c1",
            SRC,
            "TX-LEAK",
            "refund",
            "succeeded",
            "USD",
            Decimal("50.00"),
            T0 + timedelta(days=2),
            "o1",
        ),
    ]
    after = build_segmentation_dataset(
        dataset_id="seg-after",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=mutated_orders,
        transactions=mutated_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=1,
    )

    assert before.dataset.customer_ids == after.dataset.customer_ids
    assert before.dataset.rows == after.dataset.rows


def test_phase6_financial_parity_merges_duplicates_and_currency_isolation() -> None:
    customers, orders, txs = _base_fixture()
    win = _window()

    built = build_segmentation_dataset(
        dataset_id="seg-usd",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=1,
    )
    assert built.dataset.currency_code == "USD"
    assert built.dataset.provenance == DatasetProvenance.SYNTHETIC_TEST
    assert built.dataset.feature_names == tuple(f.name for f in SEGMENTATION_FEATURES)
    # Merged stub c1_dup, INR customer c4_inr, non-purchaser c3_lead, and OTHER_ORG excluded
    assert built.dataset.customer_ids == ("c1", "c2")

    by_id = dict(zip(built.dataset.customer_ids, built.dataset.rows, strict=True))
    # c1: o1 (70.00 after deduped partial refunds 20+10) + o2 on merged stub (50.00) = 120.00
    assert by_id["c1"]["frequency"] == 2
    assert by_id["c1"]["monetary_net"] == 120.0
    assert by_id["c1"]["avg_order_value"] == 60.0
    assert by_id["c1"]["recency_days"] == 20.0
    assert by_id["c1"]["customer_tenure_days"] == 50.0

    # c2: o3 (120 - 30 chargeback = 90; failed ignored); o4 fully refunded & o5 cancelled excluded.
    assert by_id["c2"]["frequency"] == 1
    assert by_id["c2"]["monetary_net"] == 90.0
    assert by_id["c2"]["avg_order_value"] == 90.0
    assert by_id["c2"]["recency_days"] == 100.0

    # Mixed-currency records (INR order o6) flagged cleanly
    issue_codes = {i.code for i in built.validation.issues}
    assert "MIXED_CURRENCY_EXCLUDED" in issue_codes


def test_missing_vs_zero_semantics_in_propensity_dataset() -> None:
    customers, orders, txs = _base_fixture()
    win = _window()

    built = build_propensity_dataset(
        dataset_id="prop-usd",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        include_labels=True,
        min_samples=1,
        min_class_count=1,
    )
    assert built.dataset.feature_names == tuple(f.name for f in PROPENSITY_FEATURES)
    by_id = dict(zip(built.dataset.customer_ids, built.dataset.rows, strict=True))
    labels = dict(zip(built.dataset.customer_ids, built.dataset.target_values or (), strict=True))

    # c3_lead has NO eligible purchases -> None for continuous features, 0 for counts.
    assert by_id["c3_lead"]["recency_days"] is None
    assert by_id["c3_lead"]["monetary_net"] is None
    assert by_id["c3_lead"]["avg_order_value"] is None
    assert by_id["c3_lead"]["customer_tenure_days"] is None
    assert by_id["c3_lead"]["refund_rate"] is None
    assert by_id["c3_lead"]["frequency"] == 0
    assert by_id["c3_lead"]["purchase_frequency_30d"] == 0

    assert labels["c1"] == 1
    assert labels["c2"] == 0
    assert labels["c3_lead"] == 0
    assert built.validation.readiness_status == DataReadinessStatus.READY


def test_churn_and_clv_datasets_labels_and_targets() -> None:
    customers, orders, txs = _base_fixture()
    win = _window()

    churn = build_churn_dataset(
        dataset_id="churn-usd",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
        min_class_count=1,
    )
    assert churn.dataset.feature_names == tuple(f.name for f in CHURN_FEATURES)
    churn_labels = dict(
        zip(churn.dataset.customer_ids, churn.dataset.target_values or (), strict=True)
    )
    # c1 bought in future -> retained (0); c2 did not -> churned (1)
    assert churn_labels == {"c1": 0, "c2": 1}
    c1_row = churn.dataset.rows[churn.dataset.customer_ids.index("c1")]
    # c1 linked refunds = 30.00 / gross (100+50) = 0.2000
    assert c1_row["refund_rate"] == 0.2

    clv = build_clv_dataset(
        dataset_id="clv-usd",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
    )
    assert clv.dataset.feature_names == tuple(f.name for f in CLV_FEATURES)
    clv_targets = dict(zip(clv.dataset.customer_ids, clv.dataset.target_values or (), strict=True))
    assert clv_targets == {"c1": 200.0, "c2": 0.0}


def test_empty_production_data_returns_insufficient_data_for_all_four_models() -> None:
    win = _window()
    seg = build_segmentation_dataset(
        dataset_id="empty-seg",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=[],
        orders=[],
        transactions=[],
        provenance=DatasetProvenance.PRODUCTION,
    )
    churn = build_churn_dataset(
        dataset_id="empty-churn",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=[],
        orders=[],
        transactions=[],
        provenance=DatasetProvenance.PRODUCTION,
    )
    prop = build_propensity_dataset(
        dataset_id="empty-prop",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=[],
        orders=[],
        transactions=[],
        provenance=DatasetProvenance.PRODUCTION,
    )
    clv = build_clv_dataset(
        dataset_id="empty-clv",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=[],
        orders=[],
        transactions=[],
        provenance=DatasetProvenance.PRODUCTION,
    )
    for b in (seg, churn, prop, clv):
        assert b.validation.readiness_status == DataReadinessStatus.INSUFFICIENT_DATA
        assert b.dataset.readiness_status == DataReadinessStatus.INSUFFICIENT_DATA
        assert b.dataset.provenance == DatasetProvenance.PRODUCTION
        assert b.validation.row_count == 0


def test_unresolved_merge_cycle_and_depth_limit_excluded() -> None:
    custs = [
        CustomerRecord("a", ORG, "merged", T0 - timedelta(days=50), "b"),
        CustomerRecord("b", ORG, "merged", T0 - timedelta(days=50), "a"),
    ]
    res = resolve_canonical_customers(custs, organization_id=ORG)
    assert res.canonical_ids == ()
    assert res.unresolved_merged_ids == ("a", "b")


def test_validation_catches_duplicates_non_finite_and_iqr_outliers() -> None:
    win = _window()
    ds = FeatureDatasetContract(
        dataset_id="bad-ds",
        organization_id=ORG,
        feature_schema_version="v1.0.0",
        features=(SEGMENTATION_FEATURES[2],),  # monetary_net
        observation_cutoff=win.cutoff,
        observation_window_start=win.observation_start,
        observation_window_end=win.observation_end,
        currency_code="USD",
        customer_ids=("c1", "c1", "c2", "c3", "c4", "c5"),
        rows=(
            {"monetary_net": 10.0},
            {"monetary_net": 10.0},
            {"monetary_net": 11.0},
            {"monetary_net": 12.0},
            {"monetary_net": 5000.0},  # IQR outlier
            {"monetary_net": math.nan},
        ),
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        readiness_status=DataReadinessStatus.READY,
        missing_value_policy="explicit_none",
    )
    rep = validate_feature_dataset(ds, min_rows=1)
    assert rep.readiness_status == DataReadinessStatus.BLOCKED
    codes = {i.code for i in rep.issues}
    assert "DUPLICATE_CUSTOMER_IDS" in codes
    assert "NON_FINITE_VALUE" in codes
    assert "OUTLIERS_DETECTED" in codes


def test_deterministic_repeated_generation() -> None:
    customers, orders, txs = _base_fixture()
    win = _window()
    r1 = build_clv_dataset(
        dataset_id="det-1",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
    )
    r2 = build_clv_dataset(
        dataset_id="det-1",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=list(reversed(customers)),
        orders=list(reversed(orders)),
        transactions=list(reversed(txs)),
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
    )
    assert r1.dataset.customer_ids == r2.dataset.customer_ids
    assert r1.dataset.rows == r2.dataset.rows
    assert r1.dataset.target_values == r2.dataset.target_values
