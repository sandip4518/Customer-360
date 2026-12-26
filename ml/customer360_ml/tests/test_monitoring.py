"""Stage 7 ML monitoring unit tests (drift, PSI, KS, TVD, prediction drift, performance)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest

from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.monitoring import (
    MonitoringStatus,
    MonitoringThresholds,
    compute_ks_statistic,
    compute_psi,
    detect_categorical_feature_drift,
    detect_numeric_feature_drift,
    detect_prediction_drift,
    evaluate_churn_monitoring,
    evaluate_clv_monitoring,
    evaluate_propensity_monitoring,
)

ORG_ID = "11111111-1111-4111-8111-111111111111"
SRC_ID = "22222222-2222-4222-8222-222222222222"


def test_numeric_drift_psi_ks_missing_and_zero_variance() -> None:
    rng = np.random.default_rng(42)
    ref = rng.normal(50.0, 10.0, size=200).tolist()
    same = rng.normal(50.0, 10.0, size=200).tolist()
    shifted = rng.normal(80.0, 10.0, size=200).tolist()

    r_ok = detect_numeric_feature_drift("monetary_net", ref, same)
    assert r_ok.status in {MonitoringStatus.HEALTHY, MonitoringStatus.WARNING}
    assert r_ok.psi is not None and r_ok.psi < 0.15
    assert r_ok.ks_statistic is not None and 0.0 <= r_ok.ks_statistic <= 1.0

    r_shift = detect_numeric_feature_drift("monetary_net", ref, shifted)
    assert r_shift.status == MonitoringStatus.CRITICAL
    assert r_shift.psi is not None and r_shift.psi >= 0.25
    assert r_shift.ks_statistic is not None and r_shift.ks_statistic >= 0.20

    # Zero variance constant feature
    const_ref = [5.0] * 50
    const_same = [5.0] * 50
    const_diff = [5.0] * 25 + [9.0] * 25
    psi_zero, zflag = compute_psi(np.asarray(const_ref), np.asarray(const_same))
    assert psi_zero == 0.0 and zflag is True
    r_z = detect_numeric_feature_drift("const_feat", const_ref, const_diff)
    assert r_z.zero_variance is True
    assert r_z.psi is not None and r_z.psi > 0.25

    # Missing values tracked separately + small sample size -> INSUFFICIENT_DATA
    small = [1.0, 2.0, None, float("nan"), 3.0]
    r_small = detect_numeric_feature_drift("small_feat", small, small)
    assert r_small.status == MonitoringStatus.INSUFFICIENT_DATA
    assert r_small.reference_summary is not None
    assert r_small.reference_summary.missing_count == 2

    # KS bounds
    d, p = compute_ks_statistic(np.asarray(ref), np.asarray(shifted))
    assert 0.5 < d <= 1.0 and p is not None and p < 0.01


def test_categorical_drift_and_unseen_categories() -> None:
    ref = ["web"] * 40 + ["mobile"] * 40 + ["store"] * 20
    cur = ["web"] * 20 + ["mobile"] * 30 + ["kiosk"] * 50
    res = detect_categorical_feature_drift("channel", ref, cur)
    assert res.status == MonitoringStatus.CRITICAL
    assert res.unseen_categories == ("kiosk",)
    assert res.tvd is not None and res.tvd == pytest.approx(0.5, abs=0.01)

    res_small = detect_categorical_feature_drift("channel", ["a"] * 5, ["b"] * 5)
    assert res_small.status == MonitoringStatus.INSUFFICIENT_DATA


def test_prediction_drift_currency_and_invalid_outputs() -> None:
    rng = np.random.default_rng(7)
    ref_p = rng.uniform(0.1, 0.4, size=100).tolist()
    cur_p = rng.uniform(0.6, 0.9, size=100).tolist()
    dr = detect_prediction_drift(
        model_type="churn_classification",
        reference_values=ref_p,
        current_values=cur_p,
        decision_threshold=0.5,
    )
    assert dr.status == MonitoringStatus.CRITICAL
    assert dr.threshold_positive_rate_ref == 0.0
    assert dr.threshold_positive_rate_cur == 1.0

    # CLV requires currency & flags negative outputs loudly
    with pytest.raises(ValueError, match="currency_code"):
        detect_prediction_drift(
            model_type="value_regression",
            reference_values=[10.0] * 40,
            current_values=[10.0] * 40,
        )
    clv_neg = detect_prediction_drift(
        model_type="value_regression",
        reference_values=[100.0] * 40,
        current_values=[-5.0] + [100.0] * 39,
        currency_code="USD",
    )
    assert clv_neg.invalid_output_count == 1
    assert clv_neg.status == MonitoringStatus.CRITICAL


def test_outcome_performance_monitoring_and_follow_up_maturity() -> None:
    t0 = datetime(2026, 6, 1, tzinfo=UTC)
    win = TemporalWindow.for_observation(cutoff=t0, lookback_days=180)
    customers: list[CustomerRecord] = []
    orders: list[OrderRecord] = []
    txs: list[TransactionRecord] = []
    ch_preds: dict[str, float] = {}
    pr_preds: dict[str, float] = {}
    clv_preds: dict[str, float] = {}

    for i in range(30):
        cid = f"c-{i:03d}"
        customers.append(CustomerRecord(cid, ORG_ID, "active", t0 - timedelta(days=150)))
        o_ts = t0 - timedelta(days=20)
        oid = f"oh-{i:03d}"
        orders.append(
            OrderRecord(oid, ORG_ID, cid, SRC_ID, oid, "paid", "USD", Decimal("100"), o_ts)
        )
        txs.append(
            TransactionRecord(
                f"t-{oid}",
                ORG_ID,
                cid,
                SRC_ID,
                f"t-{oid}",
                "payment",
                "succeeded",
                "USD",
                Decimal("100"),
                o_ts,
                oid,
            )
        )
        retained = i % 2 == 0
        if retained:
            foid = f"of-{i:03d}"
            fts = t0 + timedelta(days=15)
            orders.append(
                OrderRecord(foid, ORG_ID, cid, SRC_ID, foid, "paid", "USD", Decimal("80"), fts)
            )
            txs.append(
                TransactionRecord(
                    f"t-{foid}",
                    ORG_ID,
                    cid,
                    SRC_ID,
                    f"t-{foid}",
                    "payment",
                    "succeeded",
                    "USD",
                    Decimal("80"),
                    fts,
                    foid,
                )
            )
        # Deliberately poor predictions to verify degradation detection
        ch_preds[cid] = 0.9 if retained else 0.1
        pr_preds[cid] = 0.1 if retained else 0.9
        clv_preds[cid] = 10.0

    # Incomplete follow-up -> MUST return INSUFFICIENT_DATA!
    inc = evaluate_churn_monitoring(
        organization_id=ORG_ID,
        currency_code="USD",
        window=win,
        data_available_through=t0 + timedelta(days=30),
        churn_inactivity_days=90,
        predictions_by_customer=ch_preds,
        customers=customers,
        orders=orders,
        transactions=txs,
    )
    assert inc.status == MonitoringStatus.INSUFFICIENT_DATA
    assert inc.is_follow_up_complete is False

    # Matured follow-up -> computes full metrics and flags CRITICAL degradation vs baseline
    cfg = MonitoringThresholds(min_performance_samples=10)
    ch_res = evaluate_churn_monitoring(
        organization_id=ORG_ID,
        currency_code="USD",
        window=win,
        data_available_through=t0 + timedelta(days=95),
        churn_inactivity_days=90,
        predictions_by_customer=ch_preds,
        customers=customers,
        orders=orders,
        transactions=txs,
        baseline_metrics={"roc_auc": 0.90, "pr_auc": 0.90, "brier_score": 0.10},
        thresholds=cfg,
    )
    assert ch_res.is_follow_up_complete is True
    assert ch_res.status == MonitoringStatus.CRITICAL
    assert ch_res.metrics["sample_count"] == 30
    assert "confusion_matrix" in ch_res.metrics

    pr_res = evaluate_propensity_monitoring(
        organization_id=ORG_ID,
        currency_code="USD",
        window=win,
        data_available_through=t0 + timedelta(days=40),
        horizon_days=30,
        predictions_by_customer=pr_preds,
        customers=customers,
        orders=orders,
        transactions=txs,
        baseline_metrics={"roc_auc": 0.85, "brier_score": 0.12},
        thresholds=cfg,
    )
    assert pr_res.status == MonitoringStatus.CRITICAL

    clv_res = evaluate_clv_monitoring(
        organization_id=ORG_ID,
        currency_code="USD",
        window=win,
        data_available_through=t0 + timedelta(days=100),
        horizon_days=90,
        predictions_by_customer=clv_preds,
        customers=customers,
        orders=orders,
        transactions=txs,
        baseline_metrics={"mae": 10.0},
        thresholds=cfg,
    )
    assert clv_res.status == MonitoringStatus.CRITICAL
    assert clv_res.currency_code == "USD"
    assert clv_res.metrics["mae"] > 20.0


def test_independent_hand_calculated_psi_ks_tvd_and_refund_clv() -> None:
    # 1. Exact hand-calculated 2-bin PSI:
    #    ref has 50% in (-inf, 10) and 50% in [10, +inf)
    #    cur has 80% in (-inf, 10) and 20% in [10, +inf)
    #    PSI = (0.8 - 0.5)*ln(0.8/0.5) + (0.2 - 0.5)*ln(0.2/0.5) = 0.415888...
    import math

    ref = np.asarray([0.0] * 50 + [10.0] * 50, dtype=np.float64)
    cur = np.asarray([0.0] * 80 + [10.0] * 20, dtype=np.float64)
    psi_val, zero_var = compute_psi(ref, cur, n_bins=2)
    expected_psi = (0.8 - 0.5) * math.log(0.8 / 0.5) + (0.2 - 0.5) * math.log(0.2 / 0.5)
    assert zero_var is False
    assert psi_val == pytest.approx(expected_psi, abs=1e-5)

    # 2. Exact hand-calculated two-sample KS D:
    #    ref=[1,2,3,4], cur=[3,4,5,6] -> max |F_ref(2) - F_cur(2)| = |0.5 - 0.0| = 0.5
    d_val, p_val = compute_ks_statistic(
        np.asarray([1.0, 2.0, 3.0, 4.0]),
        np.asarray([3.0, 4.0, 5.0, 6.0]),
    )
    assert d_val == pytest.approx(0.5, abs=1e-6)
    assert p_val is not None and 0.0 <= p_val <= 1.0

    # Identical arrays -> D == 0.0 and p_val == 1.0
    d_eq, p_eq = compute_ks_statistic(np.asarray([1.0, 2.0, 3.0]), np.asarray([1.0, 2.0, 3.0]))
    assert d_eq == 0.0 and p_eq == 1.0

    # 3. Exact hand-calculated TVD with non-trivial fractions:
    #    ref: A=20/30, B=10/30; cur: A=10/30, B=10/30, C=10/30 -> TVD = 0.5*(1/3 + 0 + 1/3) = 1/3
    res_cat = detect_categorical_feature_drift(
        "tier",
        ["A"] * 20 + ["B"] * 10,
        ["A"] * 10 + ["B"] * 10 + ["C"] * 10,
    )
    assert res_cat.tvd == pytest.approx(1.0 / 3.0, abs=1e-5)
    assert res_cat.unseen_categories == ("C",)

    # 4. Refund/chargeback reduces actual matured CLV target cleanly (matches Stage 4)
    t0 = datetime(2026, 6, 1, tzinfo=UTC)
    win = TemporalWindow.for_observation(cutoff=t0, lookback_days=90)
    custs = [CustomerRecord("c1", ORG_ID, "active", t0 - timedelta(days=60))]
    ords = [
        OrderRecord(
            "oh",
            ORG_ID,
            "c1",
            SRC_ID,
            "oh",
            "paid",
            "USD",
            Decimal("100.00"),
            t0 - timedelta(days=10),
        ),
        OrderRecord(
            "of",
            ORG_ID,
            "c1",
            SRC_ID,
            "of",
            "partially_refunded",
            "USD",
            Decimal("200.00"),
            t0 + timedelta(days=10),
        ),
    ]
    txs = [
        TransactionRecord(
            "th",
            ORG_ID,
            "c1",
            SRC_ID,
            "th",
            "payment",
            "succeeded",
            "USD",
            Decimal("100.00"),
            t0 - timedelta(days=10),
            "oh",
        ),
        TransactionRecord(
            "tfp",
            ORG_ID,
            "c1",
            SRC_ID,
            "tfp",
            "payment",
            "succeeded",
            "USD",
            Decimal("200.00"),
            t0 + timedelta(days=10),
            "of",
        ),
        TransactionRecord(
            "tfr",
            ORG_ID,
            "c1",
            SRC_ID,
            "tfr",
            "refund",
            "succeeded",
            "USD",
            Decimal("50.00"),
            t0 + timedelta(days=12),
            "of",
        ),
        TransactionRecord(
            "tfc",
            ORG_ID,
            "c1",
            SRC_ID,
            "tfc",
            "chargeback",
            "succeeded",
            "USD",
            Decimal("25.00"),
            t0 + timedelta(days=15),
            "of",
        ),
    ]
    # Net future CLV = 200 - 50 - 25 = 125.00; predicted = 100.00 -> MAE = 25.00, residual = +25.00
    clv_m = evaluate_clv_monitoring(
        organization_id=ORG_ID,
        currency_code="USD",
        window=win,
        data_available_through=t0 + timedelta(days=100),
        horizon_days=90,
        predictions_by_customer={"c1": 100.0},
        customers=custs,
        orders=ords,
        transactions=txs,
        thresholds=MonitoringThresholds(min_performance_samples=1),
    )
    assert clv_m.metrics["mae"] == pytest.approx(25.0, abs=1e-6)
    assert clv_m.metrics["mean_residual"] == pytest.approx(25.0, abs=1e-6)
