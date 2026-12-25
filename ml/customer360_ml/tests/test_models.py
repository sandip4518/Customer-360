"""Comprehensive Stage 4 model tests (explicitly tagged SYNTHETIC_TEST fixtures only).

NOTE: Metrics produced here validate algorithm correctness and pipeline invariants ONLY.
They do NOT represent production model performance.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from customer360_ml.artifacts import load_model_artifact, save_model_artifact
from customer360_ml.churn import (
    ChurnClassifierConfig,
    predict_churn_probabilities,
    train_churn_classifier,
)
from customer360_ml.clv import ClvRegressorConfig, predict_clv_values, train_clv_regressor
from customer360_ml.contracts import (
    DatasetProvenance,
    LifecycleTransitionError,
    ModelStatus,
    validate_activation_eligibility,
)
from customer360_ml.features import (
    CustomerRecord,
    OrderRecord,
    TemporalWindow,
    TransactionRecord,
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
    build_segmentation_dataset,
)
from customer360_ml.propensity import (
    PropensityClassifierConfig,
    predict_propensity_probabilities,
    train_propensity_classifier,
)
from customer360_ml.segmentation import (
    KMeansConfig,
    predict_kmeans_segments,
    train_kmeans_segmentation,
)
from customer360_ml.training import (
    TemporalSplitWindows,
    assert_temporal_partition_ordering,
    build_churn_targets,
    build_clv_targets,
    build_propensity_targets,
    select_best_by_validation_metric,
)

ORG = "org-syn-stage4"
SRC = "src-syn"
TRAIN_T0 = datetime(2026, 3, 1, tzinfo=UTC)
VAL_T0 = datetime(2026, 5, 1, tzinfo=UTC)  # TRAIN_T0 + 60d <= VAL_T0
HOLDOUT_T0 = datetime(2026, 7, 1, tzinfo=UTC)  # VAL_T0 + 60d <= HOLDOUT_T0
HORIZON = 30
LOOKBACK = 90


def _generate_synthetic_commerce(
    n_customers: int = 80,
    *,
    seed: int = 7,
) -> tuple[list[CustomerRecord], list[OrderRecord], list[TransactionRecord]]:
    rng = random.Random(seed)
    customers: list[CustomerRecord] = []
    orders: list[OrderRecord] = []
    txs: list[TransactionRecord] = []
    o_idx = 0

    for i in range(n_customers):
        cid = f"c{i:03d}"
        is_frequent = i % 2 == 0
        customers.append(CustomerRecord(cid, ORG, "active", TRAIN_T0 - timedelta(days=120)))

        # Orders across train, val, and holdout timelines
        base_days = [-80, -50, -25, -10] if is_frequent else [-75]
        for d in base_days:
            o_idx += 1
            oid = f"o{o_idx}"
            amt = Decimal(str(rng.randint(80, 220) if is_frequent else rng.randint(20, 60)))
            odt = TRAIN_T0 + timedelta(days=d)
            orders.append(
                OrderRecord(oid, ORG, cid, SRC, f"E-{o_idx}", "fulfilled", "USD", amt, odt)
            )
            txs.append(
                TransactionRecord(
                    f"t{o_idx}",
                    ORG,
                    cid,
                    SRC,
                    f"T-{o_idx}",
                    "payment",
                    "succeeded",
                    "USD",
                    amt,
                    odt,
                    oid,
                )
            )
            if o_idx % 9 == 0:
                ref = Decimal("10.00")
                txs.append(
                    TransactionRecord(
                        f"tr{o_idx}",
                        ORG,
                        cid,
                        SRC,
                        f"TR-{o_idx}",
                        "refund",
                        "succeeded",
                        "USD",
                        ref,
                        odt + timedelta(days=1),
                        oid,
                    )
                )

        # Future orders across windows so both classes exist in train & validation
        future_offsets = [12, 45, 72, 105, 135] if is_frequent else ([15] if i % 6 == 1 else [])
        for off in future_offsets:
            o_idx += 1
            oid = f"o{o_idx}"
            amt = Decimal(str(rng.randint(60, 180)))
            odt = TRAIN_T0 + timedelta(days=off)
            orders.append(OrderRecord(oid, ORG, cid, SRC, f"E-{o_idx}", "paid", "USD", amt, odt))
            txs.append(
                TransactionRecord(
                    f"t{o_idx}",
                    ORG,
                    cid,
                    SRC,
                    f"T-{o_idx}",
                    "payment",
                    "succeeded",
                    "USD",
                    amt,
                    odt,
                    oid,
                )
            )
    return customers, orders, txs


def test_target_contracts_exclude_incomplete_follow_up() -> None:
    custs, orders, txs = _generate_synthetic_commerce(20)
    win = TemporalWindow.for_supervised(
        cutoff=TRAIN_T0, lookback_days=LOOKBACK, horizon_days=HORIZON
    )
    incomplete_end = TRAIN_T0 + timedelta(days=5)  # < TRAIN_T0 + 30d

    churn_t = build_churn_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=incomplete_end,
        churn_inactivity_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert churn_t.is_follow_up_complete is False
    assert churn_t.labels == {}
    assert churn_t.excluded_count == 20

    prop_t = build_propensity_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=incomplete_end,
        horizon_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert prop_t.is_follow_up_complete is False
    assert prop_t.labels == {}

    clv_t = build_clv_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=incomplete_end,
        horizon_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert clv_t.is_follow_up_complete is False
    assert clv_t.targets == {}

    # Complete follow-up yields valid labels with zero invented values
    complete_end = TRAIN_T0 + timedelta(days=HORIZON)
    churn_ok = build_churn_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=complete_end,
        churn_inactivity_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert churn_ok.is_follow_up_complete is True
    assert churn_ok.positive_count > 0 and churn_ok.negative_count > 0


def test_kmeans_segmentation_deterministic_and_handles_edge_cases() -> None:
    custs, orders, txs = _generate_synthetic_commerce(40)
    win = TemporalWindow.for_observation(cutoff=TRAIN_T0, lookback_days=LOOKBACK)
    ds = build_segmentation_dataset(
        dataset_id="seg-syn",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=10,
    ).dataset

    r1 = train_kmeans_segmentation(
        ds, model_id="seg-1", model_version="v1", config=KMeansConfig(n_clusters=3, random_seed=42)
    )
    r2 = train_kmeans_segmentation(
        ds, model_id="seg-2", model_version="v1", config=KMeansConfig(n_clusters=3, random_seed=42)
    )
    assert r1.status == ModelStatus.TRAINED
    assert r1.model_metadata is not None and r1.model_metadata.is_active is False
    assert r1.evaluation is not None
    assert r1.evaluation.dataset_provenance == DatasetProvenance.SYNTHETIC_TEST

    p1 = predict_kmeans_segments(r1.fitted_pipeline, ds, model_id="seg-1", model_version="v1")
    p2 = predict_kmeans_segments(r2.fitted_pipeline, ds, model_id="seg-2", model_version="v1")
    assert [r.prediction_value for r in p1.predictions] == [
        r.prediction_value for r in p2.predictions
    ]
    assert all(r.explanation["cluster_label"].startswith("cluster_") for r in p1.predictions)

    # Empty dataset -> INSUFFICIENT_DATA (never fake success)
    empty_ds = build_segmentation_dataset(
        dataset_id="seg-empty",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=[],
        orders=[],
        transactions=[],
        provenance=DatasetProvenance.PRODUCTION,
    ).dataset
    r_empty = train_kmeans_segmentation(empty_ds, model_id="seg-e", model_version="v1")
    assert r_empty.status == ModelStatus.INSUFFICIENT_DATA


def test_churn_propensity_clv_temporal_training_and_selection() -> None:
    custs, orders, txs = _generate_synthetic_commerce(80)
    splits = TemporalSplitWindows(
        train_cutoff=TRAIN_T0,
        validation_cutoff=VAL_T0,
        holdout_cutoff=HOLDOUT_T0,
        horizon_days=HORIZON,
    )
    w_train = TemporalWindow.for_supervised(
        cutoff=splits.train_cutoff, lookback_days=LOOKBACK, horizon_days=HORIZON
    )
    w_val = TemporalWindow.for_supervised(
        cutoff=splits.validation_cutoff, lookback_days=LOOKBACK, horizon_days=HORIZON
    )
    w_hold = TemporalWindow.for_supervised(
        cutoff=splits.holdout_cutoff, lookback_days=LOOKBACK, horizon_days=HORIZON
    )

    # 1. Churn (LogisticRegression baseline vs RandomForest)
    ch_tr = build_churn_dataset(
        dataset_id="ch-tr",
        organization_id=ORG,
        currency_code="USD",
        window=w_train,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
        min_class_count=2,
    ).dataset
    ch_va = build_churn_dataset(
        dataset_id="ch-va",
        organization_id=ORG,
        currency_code="USD",
        window=w_val,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
        min_class_count=2,
    ).dataset
    ch_ho = build_churn_dataset(
        dataset_id="ch-ho",
        organization_id=ORG,
        currency_code="USD",
        window=w_hold,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
        min_class_count=0,
    ).dataset
    assert_temporal_partition_ordering(ch_tr, ch_va, ch_ho)

    c_lr = train_churn_classifier(
        ch_tr,
        ch_va,
        model_id="ch-lr",
        model_version="v1",
        config=ChurnClassifierConfig(
            algorithm="logistic_regression", horizon_days=HORIZON, min_samples=10, min_class_count=2
        ),
    )
    c_rf = train_churn_classifier(
        ch_tr,
        ch_va,
        model_id="ch-rf",
        model_version="v1",
        config=ChurnClassifierConfig(
            algorithm="random_forest",
            horizon_days=HORIZON,
            n_estimators=40,
            min_samples=10,
            min_class_count=2,
        ),
    )
    assert c_lr.status == ModelStatus.TRAINED and c_rf.status == ModelStatus.TRAINED
    best = select_best_by_validation_metric(
        [c_lr, c_rf], metric_name="pr_auc", higher_is_better=True
    )
    assert best is not None
    ch_preds = predict_churn_probabilities(
        best.fitted_pipeline, ch_va, model_id="ch-best", model_version="v1", horizon_days=HORIZON
    )
    assert all(0.0 <= (p.probability or 0.0) <= 1.0 for p in ch_preds.predictions)

    # Synthetic model activation must be blocked!
    assert best.model_metadata is not None
    assert best.model_metadata.is_active is False
    with pytest.raises(LifecycleTransitionError, match="synthetic_test"):
        validate_activation_eligibility(
            status=best.model_metadata.status, provenance=best.model_metadata.dataset_provenance
        )

    # Holdout set must be refused by model selector
    c_holdout = train_churn_classifier(
        ch_tr,
        ch_va,
        model_id="ch-ho",
        model_version="v1",
        split_strategy="final_holdout",
        config=ChurnClassifierConfig(horizon_days=HORIZON, min_samples=10, min_class_count=2),
    )
    with pytest.raises(ValueError, match="final holdout"):
        select_best_by_validation_metric([c_holdout], metric_name="f1")

    # 2. Purchase Propensity
    pr_tr = build_propensity_dataset(
        dataset_id="pr-tr",
        organization_id=ORG,
        currency_code="USD",
        window=w_train,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
        min_class_count=2,
    ).dataset
    pr_va = build_propensity_dataset(
        dataset_id="pr-va",
        organization_id=ORG,
        currency_code="USD",
        window=w_val,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
        min_class_count=2,
    ).dataset
    p_lr = train_propensity_classifier(
        pr_tr,
        pr_va,
        model_id="pr-lr",
        model_version="v1",
        config=PropensityClassifierConfig(
            algorithm="logistic_regression", horizon_days=HORIZON, min_samples=10, min_class_count=2
        ),
    )
    p_rf = train_propensity_classifier(
        pr_tr,
        pr_va,
        model_id="pr-rf",
        model_version="v1",
        config=PropensityClassifierConfig(
            algorithm="random_forest",
            horizon_days=HORIZON,
            n_estimators=40,
            min_samples=10,
            min_class_count=2,
        ),
    )
    assert p_lr.status == ModelStatus.TRAINED and p_rf.status == ModelStatus.TRAINED
    p_preds = predict_propensity_probabilities(
        p_lr.fitted_pipeline, pr_va, model_id="pr-lr", model_version="v1", horizon_days=HORIZON
    )
    assert all(0.0 <= (p.probability or 0.0) <= 1.0 for p in p_preds.predictions)

    # 3. CLV Regression (single-currency)
    clv_tr = build_clv_dataset(
        dataset_id="clv-tr",
        organization_id=ORG,
        currency_code="USD",
        window=w_train,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
    ).dataset
    clv_va = build_clv_dataset(
        dataset_id="clv-va",
        organization_id=ORG,
        currency_code="USD",
        window=w_val,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=10,
    ).dataset
    clv_res = train_clv_regressor(
        clv_tr,
        clv_va,
        model_id="clv-rf",
        model_version="v1",
        config=ClvRegressorConfig(horizon_days=HORIZON, n_estimators=40, min_samples=10),
    )
    assert clv_res.status == ModelStatus.TRAINED
    assert clv_res.evaluation is not None
    clv_preds = predict_clv_values(
        clv_res.fitted_pipeline, clv_va, model_id="clv-rf", model_version="v1", horizon_days=HORIZON
    )
    assert all(p.currency_code == "USD" for p in clv_preds.predictions)

    # Currency mismatch rejected loudly
    clv_inr = build_clv_dataset(
        dataset_id="clv-inr",
        organization_id=ORG,
        currency_code="INR",
        window=w_val,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_samples=1,
    ).dataset
    with pytest.raises(ValueError, match="Currency mismatch"):
        train_clv_regressor(clv_tr, clv_inr, model_id="clv-bad", model_version="v1")


def test_temporal_split_rejects_overlapping_label_windows() -> None:
    with pytest.raises(ValueError, match="training labels are not fully observable"):
        TemporalSplitWindows(
            train_cutoff=TRAIN_T0,
            validation_cutoff=TRAIN_T0 + timedelta(days=10),
            holdout_cutoff=TRAIN_T0 + timedelta(days=90),
            horizon_days=30,
        )


def test_artifact_serialization_integrity_and_org_isolation(tmp_path: Path) -> None:
    custs, orders, txs = _generate_synthetic_commerce(20)
    win = TemporalWindow.for_observation(cutoff=TRAIN_T0, lookback_days=LOOKBACK)
    ds = build_segmentation_dataset(
        dataset_id="seg-art",
        organization_id=ORG,
        currency_code="USD",
        window=win,
        customers=custs,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=6,
    ).dataset
    res = train_kmeans_segmentation(ds, model_id="art-1", model_version="v1")
    assert res.status == ModelStatus.TRAINED

    ref = save_model_artifact(
        tmp_path,
        organization_id=ORG,
        model_type="kmeans_segmentation",
        model_id="art-1",
        model=res.fitted_pipeline,
    )
    loaded = load_model_artifact(tmp_path, organization_id=ORG, ref=ref)
    assert loaded is not None

    # Cross-org load blocked
    with pytest.raises(ValueError, match="does not belong"):
        load_model_artifact(tmp_path, organization_id="other-org", ref=ref)

    # Tampered artifact blocked via SHA-256 verification
    art_path = tmp_path / ref.storage_key
    art_path.write_bytes(art_path.read_bytes() + b"tamper")
    with pytest.raises(ValueError, match="SHA-256 integrity check failed"):
        load_model_artifact(tmp_path, organization_id=ORG, ref=ref)
