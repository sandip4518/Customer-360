"""Stage 6 ML inference unit tests (strictly SYNTHETIC_TEST fixtures, zero DB/FastAPI)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from customer360_ml.artifacts.serialization import save_model_artifact
from customer360_ml.churn.classifier import ChurnClassifierConfig, train_churn_classifier
from customer360_ml.clv.regressor import ClvRegressorConfig, train_clv_regressor
from customer360_ml.contracts.features import FeatureDatasetContract, FeatureSpec
from customer360_ml.contracts.predictions import (
    PredictionBatchContract,
    PredictionRecordContract,
)
from customer360_ml.contracts.status import (
    DataReadinessStatus,
    DatasetProvenance,
    ModelType,
    PredictionType,
)
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.features.dataset_builder import (
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
)
from customer360_ml.features.feature_definitions import (
    FEATURE_DEFINITIONS_VERSION,
    FEATURE_SCHEMA_VERSION,
)
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.prediction import (
    InferenceStatus,
    load_verified_pipeline,
    prepare_inference_features,
    run_model_inference,
    validate_inference_schema_and_features,
    validate_prediction_outputs,
)
from customer360_ml.propensity.classifier import (
    PropensityClassifierConfig,
    train_propensity_classifier,
)

ORG_ID = "11111111-1111-4111-8111-111111111111"
SRC_ID = "22222222-2222-4222-8222-222222222222"


def _synthetic_commerce(cutoff: datetime) -> tuple[
    list[CustomerRecord], list[OrderRecord], list[TransactionRecord]
]:
    customers: list[CustomerRecord] = []
    orders: list[OrderRecord] = []
    txs: list[TransactionRecord] = []
    for i in range(40):
        cid = f"cust-{i:03d}"
        customers.append(
            CustomerRecord(
                customer_id=cid,
                organization_id=ORG_ID,
                lifecycle_status="active",
                first_seen_at=cutoff - timedelta(days=240),
            )
        )
        # Every customer has a historical purchase before cutoff.
        amt = Decimal(str(50 + (i % 7) * 25))
        oid = f"ord-h-{i:03d}"
        o_ts = cutoff - timedelta(days=10 + (i % 60))
        orders.append(
            OrderRecord(
                order_id=oid,
                organization_id=ORG_ID,
                customer_id=cid,
                source_system_id=SRC_ID,
                external_order_id=f"ext-{oid}",
                order_status="paid",
                currency_code="USD",
                total_amount=amt,
                ordered_at=o_ts,
            )
        )
        txs.append(
            TransactionRecord(
                transaction_id=f"tx-{oid}",
                organization_id=ORG_ID,
                customer_id=cid,
                source_system_id=SRC_ID,
                external_transaction_id=f"etx-{oid}",
                transaction_type="payment",
                status="succeeded",
                currency_code="USD",
                amount=amt,
                occurred_at=o_ts,
                order_id=oid,
            )
        )
        # Half buy again in future window so both binary classes exist.
        if i % 2 == 0:
            f_oid = f"ord-f-{i:03d}"
            f_ts = cutoff + timedelta(days=15)
            f_amt = Decimal(str(75 + (i % 5) * 20))
            orders.append(
                OrderRecord(
                    order_id=f_oid,
                    organization_id=ORG_ID,
                    customer_id=cid,
                    source_system_id=SRC_ID,
                    external_order_id=f"ext-{f_oid}",
                    order_status="paid",
                    currency_code="USD",
                    total_amount=f_amt,
                    ordered_at=f_ts,
                )
            )
            txs.append(
                TransactionRecord(
                    transaction_id=f"tx-{f_oid}",
                    organization_id=ORG_ID,
                    customer_id=cid,
                    source_system_id=SRC_ID,
                    external_transaction_id=f"etx-{f_oid}",
                    transaction_type="payment",
                    status="succeeded",
                    currency_code="USD",
                    amount=f_amt,
                    occurred_at=f_ts,
                    order_id=f_oid,
                )
            )
    return customers, orders, txs


def test_inference_all_three_models_and_artifact_roundtrip(tmp_path: Path) -> None:
    t0 = datetime(2026, 6, 1, tzinfo=UTC)
    t1 = datetime(2026, 9, 1, tzinfo=UTC)
    customers, orders, txs = _synthetic_commerce(t0)

    train_win = TemporalWindow.for_supervised(cutoff=t0, lookback_days=200, horizon_days=90)
    eval_win = TemporalWindow.for_supervised(cutoff=t1, lookback_days=200, horizon_days=90)
    # Add post-t1 purchases for eval labels.
    eval_orders = list(orders)
    eval_txs = list(txs)
    for i in range(40):
        if i % 3 == 0:
            cid = f"cust-{i:03d}"
            oid = f"ord-e-{i:03d}"
            ts = t1 + timedelta(days=10)
            eval_orders.append(
                OrderRecord(oid, ORG_ID, cid, SRC_ID, oid, "paid", "USD", Decimal("100.00"), ts)
            )
            eval_txs.append(
                TransactionRecord(
                    f"tx-{oid}", ORG_ID, cid, SRC_ID, f"tx-{oid}", "payment", "succeeded",
                    "USD", Decimal("100.00"), ts, oid,
                )
            )

    ch_tr = build_churn_dataset(
        dataset_id="ch-tr", organization_id=ORG_ID, currency_code="USD", window=train_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10, min_class_count=2,
    ).dataset
    ch_ev = build_churn_dataset(
        dataset_id="ch-ev", organization_id=ORG_ID, currency_code="USD", window=eval_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10, min_class_count=2,
    ).dataset
    pr_tr = build_propensity_dataset(
        dataset_id="pr-tr", organization_id=ORG_ID, currency_code="USD", window=train_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10, min_class_count=2,
    ).dataset
    pr_ev = build_propensity_dataset(
        dataset_id="pr-ev", organization_id=ORG_ID, currency_code="USD", window=eval_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10, min_class_count=2,
    ).dataset
    clv_tr = build_clv_dataset(
        dataset_id="clv-tr", organization_id=ORG_ID, currency_code="USD", window=train_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10,
    ).dataset
    clv_ev = build_clv_dataset(
        dataset_id="clv-ev", organization_id=ORG_ID, currency_code="USD", window=eval_win,
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST, min_samples=10,
    ).dataset

    ch_fit = train_churn_classifier(
        ch_tr, ch_ev, model_id="m-ch", model_version="v1",
        config=ChurnClassifierConfig(min_samples=10, min_class_count=2),
    )
    pr_fit = train_propensity_classifier(
        pr_tr, pr_ev, model_id="m-pr", model_version="v1",
        config=PropensityClassifierConfig(min_samples=10, min_class_count=2),
    )
    clv_fit = train_clv_regressor(
        clv_tr, clv_ev, model_id="m-clv", model_version="v1",
        config=ClvRegressorConfig(min_samples=10, n_estimators=20),
    )
    assert ch_fit.fitted_pipeline is not None
    assert pr_fit.fitted_pipeline is not None
    assert clv_fit.fitted_pipeline is not None

    # Save & safely load via verified artifact loader
    ch_ref = save_model_artifact(
        tmp_path, organization_id=ORG_ID, model_type="churn_classification",
        model_id="m-ch", model=ch_fit.fitted_pipeline,
    )
    loaded_ch = load_verified_pipeline(tmp_path, organization_id=ORG_ID, ref=ch_ref)

    # Add a brand-new customer with NO purchase history and a missing ID
    no_hist_cust = CustomerRecord("cust-none", ORG_ID, "active", t0 - timedelta(days=5))
    prep_ch = prepare_inference_features(
        dataset_id="inf-ch", organization_id=ORG_ID, model_type=ModelType.CHURN_CLASSIFICATION,
        currency_code="USD", observation_cutoff=t0, lookback_days=200,
        requested_customer_ids=["cust-000", "cust-none", "cust-missing"],
        customers=[*customers, no_hist_cust], orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
    )
    res_ch = run_model_inference(
        loaded_ch, prep_ch, model_type=ModelType.CHURN_CLASSIFICATION,
        model_id="m-ch", model_version="v1", horizon_days=90,
    )
    by_id = {o.customer_id: o for o in res_ch.outcomes}
    assert by_id["cust-000"].status == InferenceStatus.OK
    assert by_id["cust-000"].prediction is not None
    assert 0.0 <= (by_id["cust-000"].prediction.probability or -1.0) <= 1.0
    assert by_id["cust-none"].status == InferenceStatus.INSUFFICIENT_DATA
    assert by_id["cust-missing"].status == InferenceStatus.CUSTOMER_INELIGIBLE

    # Future-event leakage check: adding massive future orders MUST NOT alter inference value!
    future_orders = [
        *eval_orders,
        OrderRecord(
            "ord-huge-fut", ORG_ID, "cust-000", SRC_ID, "ord-huge-fut", "paid", "USD",
            Decimal("999999.00"), t0 + timedelta(seconds=1),
        ),
    ]
    prep_ch_fut = prepare_inference_features(
        dataset_id="inf-ch-2", organization_id=ORG_ID, model_type=ModelType.CHURN_CLASSIFICATION,
        currency_code="USD", observation_cutoff=t0, lookback_days=200,
        requested_customer_ids=["cust-000"],
        customers=customers, orders=future_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
    )
    res_ch_fut = run_model_inference(
        loaded_ch, prep_ch_fut, model_type=ModelType.CHURN_CLASSIFICATION,
        model_id="m-ch", model_version="v1", horizon_days=90,
    )
    assert res_ch_fut.outcomes[0].prediction is not None
    assert (
        res_ch_fut.outcomes[0].prediction.probability
        == by_id["cust-000"].prediction.probability
    )

    # Propensity & CLV roundtrip
    prep_pr = prepare_inference_features(
        dataset_id="inf-pr", organization_id=ORG_ID, model_type=ModelType.PURCHASE_PROPENSITY,
        currency_code="USD", observation_cutoff=t0, lookback_days=200,
        requested_customer_ids=["cust-001"],
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
    )
    res_pr = run_model_inference(
        pr_fit.fitted_pipeline, prep_pr, model_type=ModelType.PURCHASE_PROPENSITY,
        model_id="m-pr", model_version="v1", horizon_days=30,
    )
    assert res_pr.outcomes[0].status == InferenceStatus.OK
    assert res_pr.outcomes[0].prediction is not None
    assert 0.0 <= (res_pr.outcomes[0].prediction.probability or -1.0) <= 1.0

    prep_clv = prepare_inference_features(
        dataset_id="inf-clv", organization_id=ORG_ID, model_type=ModelType.VALUE_REGRESSION,
        currency_code="USD", observation_cutoff=t0, lookback_days=200,
        requested_customer_ids=["cust-002"],
        customers=customers, orders=eval_orders, transactions=eval_txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
    )
    res_clv = run_model_inference(
        clv_fit.fitted_pipeline, prep_clv, model_type=ModelType.VALUE_REGRESSION,
        model_id="m-clv", model_version="v1", horizon_days=180, expected_currency_code="USD",
    )
    assert res_clv.outcomes[0].status == InferenceStatus.OK
    assert res_clv.outcomes[0].prediction is not None
    assert res_clv.outcomes[0].prediction.currency_code == "USD"
    assert res_clv.outcomes[0].prediction.prediction_value >= 0.0

    # Currency mismatch rejected loudly
    with pytest.raises(ValueError, match="INVALID_CURRENCY"):
        run_model_inference(
            clv_fit.fitted_pipeline, prep_clv, model_type=ModelType.VALUE_REGRESSION,
            model_id="m-clv", model_version="v1", horizon_days=180, expected_currency_code="INR",
        )


def test_inference_schema_and_output_guards() -> None:
    now = datetime(2026, 6, 1, tzinfo=UTC)
    bad_schema_ds = FeatureDatasetContract(
        dataset_id="bad",
        organization_id=ORG_ID,
        feature_schema_version="v9.9.9",
        features=(FeatureSpec("x", "float64", True, "none", "orders"),),
        observation_cutoff=now,
        observation_window_start=now - timedelta(days=30),
        observation_window_end=now,
        currency_code="USD",
        customer_ids=("c1",),
        rows=({"x": 1.0},),
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        readiness_status=DataReadinessStatus.READY,
        missing_value_policy="explicit_none_for_missing_zero_for_counts",
        metadata={"feature_definitions_version": FEATURE_DEFINITIONS_VERSION},
    )
    with pytest.raises(ValueError, match="FEATURE_SCHEMA_MISMATCH"):
        validate_inference_schema_and_features(
            bad_schema_ds,
            expected_model_type=ModelType.CHURN_CLASSIFICATION,
            expected_schema_version=FEATURE_SCHEMA_VERSION,
        )

    # Extra/missing feature rejection & NaN/inf rejection
    t0 = now
    customers = [CustomerRecord("c1", ORG_ID, "active", t0 - timedelta(days=10))]
    orders = [OrderRecord("o1", ORG_ID, "c1", SRC_ID, "o1", "paid", "USD", Decimal("10.00"), t0)]
    txs = [
        TransactionRecord(
            "t1", ORG_ID, "c1", SRC_ID, "t1", "payment", "succeeded", "USD",
            Decimal("10.00"), t0, "o1",
        )
    ]
    prep = prepare_inference_features(
        dataset_id="ok", organization_id=ORG_ID, model_type=ModelType.CHURN_CLASSIFICATION,
        currency_code="USD", observation_cutoff=t0, lookback_days=30,
        requested_customer_ids=["c1"], customers=customers, orders=orders, transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
    )
    good = prep.built.dataset
    bad_extra = FeatureDatasetContract(
        dataset_id="extra", organization_id=ORG_ID, feature_schema_version=FEATURE_SCHEMA_VERSION,
        features=good.features, observation_cutoff=t0,
        observation_window_start=good.observation_window_start,
        observation_window_end=t0, currency_code="USD", customer_ids=("c1",),
        rows=({**good.rows[0], "unexpected_col": 1.0},),
        provenance=DatasetProvenance.SYNTHETIC_TEST, readiness_status=DataReadinessStatus.READY,
        missing_value_policy=good.missing_value_policy,
        metadata=good.metadata,
    )
    with pytest.raises(ValueError, match="extra"):
        validate_inference_schema_and_features(
            bad_extra, expected_model_type=ModelType.CHURN_CLASSIFICATION
        )

    bad_nan = FeatureDatasetContract(
        dataset_id="nan", organization_id=ORG_ID, feature_schema_version=FEATURE_SCHEMA_VERSION,
        features=good.features, observation_cutoff=t0,
        observation_window_start=good.observation_window_start,
        observation_window_end=t0, currency_code="USD", customer_ids=("c1",),
        rows=({**good.rows[0], "frequency": float("nan")},),
        provenance=DatasetProvenance.SYNTHETIC_TEST, readiness_status=DataReadinessStatus.READY,
        missing_value_policy=good.missing_value_policy,
        metadata=good.metadata,
    )
    with pytest.raises(ValueError, match="Non-finite"):
        validate_inference_schema_and_features(
            bad_nan, expected_model_type=ModelType.CHURN_CLASSIFICATION
        )

    # Negative CLV output rejected
    neg_clv = PredictionBatchContract(
        organization_id=ORG_ID, model_id="m", model_version="v1",
        feature_schema_version=FEATURE_SCHEMA_VERSION, predicted_at=t0,
        predictions=(
            PredictionRecordContract(
                customer_id="c1", model_id="m", model_version="v1",
                model_type=ModelType.VALUE_REGRESSION,
                prediction_type=PredictionType.PREDICTED_CLV,
                prediction_value=-5.0, currency_code="USD", horizon_days=180,
                predicted_at=t0, feature_schema_version=FEATURE_SCHEMA_VERSION,
            ),
        ),
    )
    with pytest.raises(ValueError, match="Negative predicted CLV"):
        validate_prediction_outputs(
            neg_clv, expected_model_type=ModelType.VALUE_REGRESSION, expected_currency_code="USD"
        )
