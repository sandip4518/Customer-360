"""Targeted boundary tests for Stage 4 review: churn, CLV follow-up, and artifact trust."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from customer360_ml.artifacts import load_model_artifact, save_model_artifact
from customer360_ml.contracts import ArtifactReference
from customer360_ml.features import (
    CustomerRecord,
    OrderRecord,
    TemporalWindow,
    TransactionRecord,
)
from customer360_ml.training import build_churn_targets, build_clv_targets

ORG = "org-rev-1"
SRC = "src-rev"
T0 = datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC)
HORIZON = 90
OUTCOME_END = T0 + timedelta(days=HORIZON)


def _cust(cid: str, days_ago: int = 120) -> CustomerRecord:
    return CustomerRecord(cid, ORG, "active", T0 - timedelta(days=days_ago))


def _ord(oid: str, cid: str, amount: str, dt: datetime, status: str = "fulfilled") -> OrderRecord:
    return OrderRecord(oid, ORG, cid, SRC, f"E-{oid}", status, "USD", Decimal(amount), dt)


def _tx(tid: str, cid: str, oid: str, ttype: str, amount: str, dt: datetime) -> TransactionRecord:
    return TransactionRecord(
        tid, ORG, cid, SRC, f"T-{tid}", ttype, "succeeded", "USD", Decimal(amount), dt, oid
    )


def test_churn_target_inactivity_threshold_and_observation_boundaries() -> None:
    win = TemporalWindow.for_supervised(cutoff=T0, lookback_days=120, horizon_days=HORIZON)
    custs = [
        _cust("c_exact_h"),  # buys at exact T0 + H -> retained (0)
        _cust("c_after_h"),  # buys at T0 + H + 1s -> churned (1)
        _cust("c_within_h"),  # buys inside horizon -> retained (0)
        _cust("c_no_future"),  # no purchase in horizon -> churned (1)
        _cust("c_at_t0"),  # prior buyer + order at exact T0 (NOT future) -> churned (1)
        _cust("c_new_hist"),  # first purchase only 2 days ago (< 14d min) -> excluded
    ]
    orders = [
        _ord("o1", "c_exact_h", "50.00", T0 - timedelta(days=30)),
        _ord("o1f", "c_exact_h", "50.00", OUTCOME_END),
        _ord("o2", "c_after_h", "50.00", T0 - timedelta(days=30)),
        _ord("o2f", "c_after_h", "50.00", OUTCOME_END + timedelta(seconds=1)),
        _ord("o3", "c_within_h", "50.00", T0 - timedelta(days=30)),
        _ord("o3f", "c_within_h", "50.00", T0 + timedelta(days=15)),
        _ord("o4", "c_no_future", "50.00", T0 - timedelta(days=30)),
        _ord("o5p", "c_at_t0", "50.00", T0 - timedelta(days=30)),
        _ord("o5", "c_at_t0", "50.00", T0),
        _ord("o6", "c_new_hist", "50.00", T0 - timedelta(days=2)),
    ]

    res = build_churn_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=OUTCOME_END,
        churn_inactivity_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=[],
        min_observation_days=14,
    )
    assert res.is_follow_up_complete is True
    assert res.labels == {
        "c_exact_h": 0,
        "c_after_h": 1,
        "c_within_h": 0,
        "c_no_future": 1,
        "c_at_t0": 1,
    }
    assert res.excluded_reasons["c_new_hist"] == "insufficient_observation_history"

    # Incomplete follow-up (1 second before T0 + H) excludes every customer
    inc = build_churn_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=OUTCOME_END - timedelta(seconds=1),
        churn_inactivity_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=[],
        min_observation_days=14,
    )
    assert inc.is_follow_up_complete is False
    assert inc.labels == {}
    assert all(v == "incomplete_future_follow_up" for v in inc.excluded_reasons.values())


def test_clv_targets_follow_up_completeness_and_future_refunds_chargebacks() -> None:
    win = TemporalWindow.for_supervised(cutoff=T0, lookback_days=120, horizon_days=HORIZON)
    custs = [_cust("c_none"), _cust("c_buy"), _cust("c_ref"), _cust("c_full_ref")]
    orders = [
        _ord("oh1", "c_none", "40.00", T0 - timedelta(days=20)),
        _ord("oh2", "c_buy", "40.00", T0 - timedelta(days=20)),
        _ord("oh3", "c_ref", "40.00", T0 - timedelta(days=20)),
        _ord("oh4", "c_full_ref", "40.00", T0 - timedelta(days=20)),
        # Future orders strictly inside (T0, T0 + H]
        _ord("of2", "c_buy", "150.00", T0 + timedelta(days=20)),
        _ord("of3", "c_ref", "100.00", T0 + timedelta(days=10)),
        _ord("of4", "c_full_ref", "80.00", T0 + timedelta(days=10)),
    ]
    txs = [
        # Partial refund + chargeback inside future window on of3 -> 100 - 20 - 15 = 65.00
        _tx("tf1", "c_ref", "of3", "refund", "20.00", T0 + timedelta(days=15)),
        _tx("tf2", "c_ref", "of3", "chargeback", "15.00", T0 + timedelta(days=25)),
        # Refund AFTER T0 + H must NOT leak into target!
        _tx("tf3", "c_buy", "of2", "refund", "50.00", OUTCOME_END + timedelta(days=5)),
        # Full refund inside future window on of4 -> net 0.00
        _tx("tf4", "c_full_ref", "of4", "refund", "80.00", T0 + timedelta(days=12)),
    ]

    # Complete follow-up: zero spend assigned ONLY because full window observed
    ok = build_clv_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=OUTCOME_END,
        horizon_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert ok.is_follow_up_complete is True
    assert ok.targets == {
        "c_none": Decimal("0.00"),
        "c_buy": Decimal("150.00"),
        "c_ref": Decimal("65.00"),
        "c_full_ref": Decimal("0.00"),
    }

    # Incomplete follow-up: MUST NOT assign 0.00 to customers with no purchases!
    inc = build_clv_targets(
        organization_id=ORG,
        currency_code="USD",
        window=win,
        data_available_through=OUTCOME_END - timedelta(days=1),
        horizon_days=HORIZON,
        customers=custs,
        orders=orders,
        transactions=txs,
    )
    assert inc.is_follow_up_complete is False
    assert inc.targets == {}
    assert all(v == "incomplete_future_follow_up" for v in inc.excluded_reasons.values())


def test_artifact_loader_enforces_serializer_canonical_key_size_and_sha256(tmp_path: Path) -> None:
    ref = save_model_artifact(
        tmp_path,
        organization_id=ORG,
        model_type="churn_classification",
        model_id="m-rev-1",
        model={"ok": True},
    )
    assert load_model_artifact(tmp_path, organization_id=ORG, ref=ref) == {"ok": True}

    # Non-joblib serializer rejected
    bad_ser = ArtifactReference(
        storage_key=ref.storage_key,
        checksum_sha256=ref.checksum_sha256,
        size_bytes=ref.size_bytes,
        serializer="pickle",
        created_at=ref.created_at,
    )
    with pytest.raises(ValueError, match="Unsupported artifact serializer"):
        load_model_artifact(tmp_path, organization_id=ORG, ref=bad_ser)

    # Arbitrary non-canonical key rejected (even inside org directory)
    bad_key = ArtifactReference(
        storage_key=f"{ORG}/uploaded.pkl",
        checksum_sha256=ref.checksum_sha256,
        size_bytes=ref.size_bytes,
        serializer="joblib",
        created_at=ref.created_at,
    )
    with pytest.raises(ValueError, match="must match"):
        load_model_artifact(tmp_path, organization_id=ORG, ref=bad_key)

    # Size mismatch rejected before deserializing
    bad_size = ArtifactReference(
        storage_key=ref.storage_key,
        checksum_sha256=ref.checksum_sha256,
        size_bytes=ref.size_bytes + 1,
        serializer="joblib",
        created_at=ref.created_at,
    )
    with pytest.raises(ValueError, match="size integrity check failed"):
        load_model_artifact(tmp_path, organization_id=ORG, ref=bad_size)

    # Tampered SHA-256 rejected
    bad_sha = ArtifactReference(
        storage_key=ref.storage_key,
        checksum_sha256="0" * 64,
        size_bytes=ref.size_bytes,
        serializer="joblib",
        created_at=ref.created_at,
    )
    with pytest.raises(ValueError, match="SHA-256 integrity check failed"):
        load_model_artifact(tmp_path, organization_id=ORG, ref=bad_sha)
