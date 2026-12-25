"""Phase 7 Stage 6 integration tests: inference pipeline, eligibility, RLS, idempotency, RBAC.

All commerce rows and trained pipelines exist strictly inside the disposable `customer360_test`
database and pytest `tmp_path` directory and are completely wiped after each test.
"""

from __future__ import annotations

import concurrent.futures
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from customer360_ml.artifacts.serialization import save_model_artifact
from customer360_ml.churn.classifier import ChurnClassifierConfig, train_churn_classifier
from customer360_ml.clv.regressor import ClvRegressorConfig, train_clv_regressor
from customer360_ml.contracts.status import DatasetProvenance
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
from customer360_ml.propensity.classifier import (
    PropensityClassifierConfig,
    train_propensity_classifier,
)
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.services.ml_model_loader import clear_model_cache


def _register_org(client: TestClient, name: str, slug: str, email: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": name,
            "organization_slug": slug,
            "full_name": f"Owner {name}",
            "email": email,
            "password": "StrongPass!1234",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _invite_login(
    client: TestClient, owner_token: str, org_id: str, slug: str, email: str, role: str
) -> str:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": email, "role": role},
    )
    assert inv.status_code == 201, inv.text
    acc = client.post(
        "/api/v1/invitations/accept",
        json={
            "token": inv.json()["invitation_token"],
            "full_name": role,
            "password": "StrongPass!1234",
        },
    )
    assert acc.status_code == 200, acc.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass!1234", "organization_slug": slug},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _seed_source(admin_engine: Engine, org_id: uuid.UUID) -> uuid.UUID:
    sid = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, system_type, "
                "is_active) VALUES (:id, :org, :key, 'Test CRM', 'crm', true)"
            ),
            {"id": sid, "org": org_id, "key": f"crm-{sid.hex[:6]}"},
        )
    return sid


def _seed_customer(
    admin_engine: Engine,
    org_id: uuid.UUID,
    name: str,
    *,
    first_seen_at: datetime,
    lifecycle_status: str = "active",
    merged_into: uuid.UUID | None = None,
) -> uuid.UUID:
    cid = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                "first_seen_at, merged_into_customer_id) "
                "VALUES (:id, :org, :name, :st, :fs, :m)"
            ),
            {
                "id": cid,
                "org": org_id,
                "name": name,
                "st": lifecycle_status,
                "fs": first_seen_at,
                "m": merged_into,
            },
        )
    return cid


def _seed_order_and_payment(
    admin_engine: Engine,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    source_id: uuid.UUID,
    amount: Decimal,
    ordered_at: datetime,
    currency: str = "USD",
) -> None:
    oid = uuid.uuid4()
    tid = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO orders (id, organization_id, customer_id, source_system_id, "
                "external_order_id, order_status, currency_code, subtotal_amount, discount_amount, "
                "tax_amount, total_amount, ordered_at) "
                "VALUES (:id, :org, :c, :s, :ext, 'paid', :cur, :amt, 0, 0, :amt, :ts)"
            ),
            {
                "id": oid,
                "org": org_id,
                "c": customer_id,
                "s": source_id,
                "ext": f"ord-{oid.hex[:8]}",
                "cur": currency,
                "amt": amount,
                "ts": ordered_at,
            },
        )
        conn.execute(
            text(
                "INSERT INTO transactions (id, organization_id, customer_id, order_id, "
                "source_system_id, external_transaction_id, transaction_type, status, "
                "currency_code, amount, occurred_at) "
                "VALUES (:id, :org, :c, :o, :s, :ext, 'payment', 'succeeded', :cur, :amt, :ts)"
            ),
            {
                "id": tid,
                "org": org_id,
                "c": customer_id,
                "o": oid,
                "s": source_id,
                "ext": f"tx-{tid.hex[:8]}",
                "cur": currency,
                "amt": amount,
                "ts": ordered_at,
            },
        )


def _train_and_save_pipelines(
    storage_root: Path, org_id: uuid.UUID, cutoff: datetime
) -> dict[str, Any]:
    """Train tiny deterministic sklearn Pipelines strictly for disposable test verification."""
    org_str = str(org_id)
    src_str = str(uuid.uuid4())
    t1 = cutoff + timedelta(days=90)
    customers: list[CustomerRecord] = []
    orders: list[OrderRecord] = []
    txs: list[TransactionRecord] = []
    for i in range(30):
        cid = f"syn-{i:03d}"
        customers.append(CustomerRecord(cid, org_str, "active", cutoff - timedelta(days=220)))
        o_ts = cutoff - timedelta(days=10 + (i % 50))
        amt = Decimal(str(50 + (i % 6) * 25))
        oid = f"o-h-{i:03d}"
        orders.append(OrderRecord(oid, org_str, cid, src_str, oid, "paid", "USD", amt, o_ts))
        txs.append(
            TransactionRecord(
                f"t-{oid}",
                org_str,
                cid,
                src_str,
                f"t-{oid}",
                "payment",
                "succeeded",
                "USD",
                amt,
                o_ts,
                oid,
            )
        )
        if i % 2 == 0:
            f_oid = f"o-f-{i:03d}"
            f_ts = cutoff + timedelta(days=15)
            f_amt = Decimal(str(60 + (i % 5) * 30))
            orders.append(
                OrderRecord(f_oid, org_str, cid, src_str, f_oid, "paid", "USD", f_amt, f_ts)
            )
            txs.append(
                TransactionRecord(
                    f"t-{f_oid}",
                    org_str,
                    cid,
                    src_str,
                    f"t-{f_oid}",
                    "payment",
                    "succeeded",
                    "USD",
                    f_amt,
                    f_ts,
                    f_oid,
                )
            )
        if i % 3 == 0:
            e_oid = f"o-e-{i:03d}"
            e_ts = t1 + timedelta(days=15)
            orders.append(
                OrderRecord(
                    e_oid, org_str, cid, src_str, e_oid, "paid", "USD", Decimal("80.00"), e_ts
                )
            )
            txs.append(
                TransactionRecord(
                    f"t-{e_oid}",
                    org_str,
                    cid,
                    src_str,
                    f"t-{e_oid}",
                    "payment",
                    "succeeded",
                    "USD",
                    Decimal("80.00"),
                    e_ts,
                    e_oid,
                )
            )

    tr_win = TemporalWindow.for_supervised(cutoff=cutoff, lookback_days=200, horizon_days=90)
    ev_win = TemporalWindow.for_supervised(cutoff=t1, lookback_days=200, horizon_days=90)

    ch_fit = train_churn_classifier(
        build_churn_dataset(
            dataset_id="ch-tr",
            organization_id=org_str,
            currency_code="USD",
            window=tr_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
            min_class_count=2,
        ).dataset,
        build_churn_dataset(
            dataset_id="ch-ev",
            organization_id=org_str,
            currency_code="USD",
            window=ev_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
            min_class_count=2,
        ).dataset,
        model_id="ch-1",
        model_version="v1",
        config=ChurnClassifierConfig(min_samples=10, min_class_count=2),
    )
    pr_fit = train_propensity_classifier(
        build_propensity_dataset(
            dataset_id="pr-tr",
            organization_id=org_str,
            currency_code="USD",
            window=tr_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
            min_class_count=2,
        ).dataset,
        build_propensity_dataset(
            dataset_id="pr-ev",
            organization_id=org_str,
            currency_code="USD",
            window=ev_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
            min_class_count=2,
        ).dataset,
        model_id="pr-1",
        model_version="v1",
        config=PropensityClassifierConfig(min_samples=10, min_class_count=2),
    )
    clv_fit = train_clv_regressor(
        build_clv_dataset(
            dataset_id="clv-tr",
            organization_id=org_str,
            currency_code="USD",
            window=tr_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
        ).dataset,
        build_clv_dataset(
            dataset_id="clv-ev",
            organization_id=org_str,
            currency_code="USD",
            window=ev_win,
            customers=customers,
            orders=orders,
            transactions=txs,
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            min_samples=10,
        ).dataset,
        model_id="clv-1",
        model_version="v1",
        config=ClvRegressorConfig(min_samples=10, n_estimators=15),
    )
    refs = {}
    for mtype, mid, pipe in (
        ("churn_classification", "ch-m1", ch_fit.fitted_pipeline),
        ("purchase_propensity", "pr-m1", pr_fit.fitted_pipeline),
        ("value_regression", "clv-m1", clv_fit.fitted_pipeline),
    ):
        assert pipe is not None
        refs[mtype] = save_model_artifact(
            storage_root, organization_id=org_str, model_type=mtype, model_id=mid, model=pipe
        )
    return refs


def _register_and_activate(
    client: TestClient,
    headers: dict[str, str],
    *,
    model_type: str,
    version: str,
    artifact_ref: Any,
    currency_code: str | None = None,
    provenance: str = "production",
    schema_version: str = FEATURE_SCHEMA_VERSION,
    activate: bool = True,
) -> dict[str, Any]:
    res = client.post(
        "/api/v1/ml/models",
        headers=headers,
        json={
            "model_type": model_type,
            "model_name": f"Test {model_type}",
            "version": version,
            "algorithm": "TestPipeline",
            "status": "trained",
            "dataset_provenance": provenance,
            "dataset_reference": "ds-test-stage6",
            "feature_schema_version": schema_version,
            "feature_definitions_version": FEATURE_DEFINITIONS_VERSION,
            "label_definition_version": "v1.0.0",
            "currency_code": currency_code,
            "artifact": {
                "artifact_key": artifact_ref.storage_key,
                "artifact_checksum_sha256": artifact_ref.checksum_sha256,
                "artifact_size_bytes": artifact_ref.size_bytes,
                "serializer": "joblib",
            },
        },
    )
    assert res.status_code == 201, res.text
    model = res.json()
    if activate:
        act = client.post(f"/api/v1/ml/models/{model['id']}/activate", headers=headers)
        assert act.status_code == 200, act.text
        return act.json()
    return model


def test_inference_unavailable_when_empty_db(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    clear_model_cache()
    auth = _register_org(live_api_client, "Empty ML", "empty-ml", "empty@example.com")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    cid = str(uuid.uuid4())

    for ep in ("churn", "propensity", "clv"):
        r = live_api_client.post(
            f"/api/v1/ml/predictions/{ep}",
            json={"customer_id": cid},
            headers=headers,
        )
        assert r.status_code == 503, r.text
        assert r.json()["error"]["code"] == "MODEL_UNAVAILABLE"

    with admin_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM customer_predictions")).scalar_one() == 0
        actions = [
            row[0]
            for row in conn.execute(
                text("SELECT action FROM audit_logs WHERE organization_id = :org"),
                {"org": auth["active_organization"]["id"]},
            ).fetchall()
        ]
    assert "ml_inference.unavailable" in actions


def test_stage6_end_to_end_inference_eligibility_cache_and_isolation(
    live_api_client: TestClient,
    admin_engine: Engine,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    clear_model_cache()
    settings: Settings = live_api_client.app.state.settings  # type: ignore[attr-defined]
    prev_dir = settings.ML_ARTIFACTS_DIR
    prev_max = settings.ML_INFERENCE_MAX_BATCH_SIZE
    settings.ML_ARTIFACTS_DIR = str(tmp_path)
    settings.ML_INFERENCE_MAX_BATCH_SIZE = 5
    try:
        org_a = _register_org(live_api_client, "Inf A", "inf-a", "infa@example.com")
        org_b = _register_org(live_api_client, "Inf B", "inf-b", "infb@example.com")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}
        org_a_id = uuid.UUID(org_a["active_organization"]["id"])
        org_b_id = uuid.UUID(org_b["active_organization"]["id"])

        cutoff = datetime(2026, 6, 1, tzinfo=UTC)
        src_a = _seed_source(admin_engine, org_a_id)
        # Canonical customer with historical purchase on a merged stub + huge future purchase!
        cust_a = _seed_customer(
            admin_engine, org_a_id, "Alice Canonical", first_seen_at=cutoff - timedelta(days=200)
        )
        cust_stub = _seed_customer(
            admin_engine,
            org_a_id,
            "Alice Old Stub",
            first_seen_at=cutoff - timedelta(days=220),
            lifecycle_status="merged",
            merged_into=cust_a,
        )
        _seed_order_and_payment(
            admin_engine, org_a_id, cust_stub, src_a, Decimal("120.00"), cutoff - timedelta(days=20)
        )
        _seed_order_and_payment(
            admin_engine,
            org_a_id,
            cust_a,
            src_a,
            Decimal("99999.00"),
            cutoff + timedelta(days=1),
        )
        cust_no_hist = _seed_customer(
            admin_engine, org_a_id, "No Hist", first_seen_at=cutoff - timedelta(days=5)
        )
        cust_b = _seed_customer(
            admin_engine, org_b_id, "Bob B", first_seen_at=cutoff - timedelta(days=100)
        )

        refs = _train_and_save_pipelines(tmp_path, org_a_id, cutoff)
        ch_m = _register_and_activate(
            live_api_client,
            h_a,
            model_type="churn_classification",
            version="ch-v1",
            artifact_ref=refs["churn_classification"],
        )
        _register_and_activate(
            live_api_client,
            h_a,
            model_type="purchase_propensity",
            version="pr-v1",
            artifact_ref=refs["purchase_propensity"],
        )
        _register_and_activate(
            live_api_client,
            h_a,
            model_type="value_regression",
            version="clv-v1",
            artifact_ref=refs["value_regression"],
            currency_code="USD",
        )
        # Register synthetic & inactive models — must NEVER be served!
        syn_m = _register_and_activate(
            live_api_client,
            h_a,
            model_type="churn_classification",
            version="ch-syn",
            artifact_ref=refs["churn_classification"],
            provenance="synthetic_test",
            activate=False,
        )
        inact_m = _register_and_activate(
            live_api_client,
            h_a,
            model_type="churn_classification",
            version="ch-inact",
            artifact_ref=refs["churn_classification"],
            activate=False,
        )
        bad_schema_m = _register_and_activate(
            live_api_client,
            h_a,
            model_type="churn_classification",
            version="ch-oldschema",
            artifact_ref=refs["churn_classification"],
            schema_version="v0.9.0",
            activate=False,
        )
        # Explicit selection rejects synthetic, inactive, schema-mismatch, and cross-tenant models
        assert (
            live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={"customer_id": str(cust_a), "model_id": syn_m["id"]},
                headers=h_a,
            ).status_code
            == 503
        )
        assert (
            live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={"customer_id": str(cust_a), "model_id": inact_m["id"]},
                headers=h_a,
            ).status_code
            == 503
        )
        assert (
            live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={"customer_id": str(cust_a), "model_id": bad_schema_m["id"]},
                headers=h_a,
            ).status_code
            == 503
        )
        assert (
            live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={"customer_id": str(cust_a), "model_id": ch_m["id"]},
                headers=h_b,
            ).status_code
            == 503
        )

        # 1. Churn single inference (loads artifact, cache_hit=False) + idempotent replay
        r_ch1 = live_api_client.post(
            "/api/v1/ml/predictions/churn",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": cutoff.isoformat(),
                "idempotency_key": "idem-churn-a1",
            },
            headers=h_a,
        )
        assert r_ch1.status_code == 200, r_ch1.text
        d1 = r_ch1.json()
        assert d1["status"] == "OK"
        assert d1["cache_hit"] is False
        assert d1["persisted_count"] == 1
        assert "artifact_key" not in r_ch1.text
        pred_id = d1["outcomes"][0]["prediction"]["id"]
        prob = d1["outcomes"][0]["prediction"]["prediction_probability"]
        assert 0.0 <= float(prob) <= 1.0

        # Second call replays exact row directly BEFORE touching the model loader
        r_ch2 = live_api_client.post(
            "/api/v1/ml/predictions/churn",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": cutoff.isoformat(),
                "idempotency_key": "idem-churn-a1",
            },
            headers=h_a,
        )
        assert r_ch2.status_code == 200
        d2 = r_ch2.json()
        assert d2["cache_hit"] is False
        assert d2["replayed_count"] == 1
        assert d2["outcomes"][0]["replayed"] is True
        assert d2["outcomes"][0]["prediction"]["id"] == pred_id

        # Non-idempotent call hits the in-process bounded LRU model cache
        r_ch_cached = live_api_client.post(
            "/api/v1/ml/predictions/churn",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": cutoff.isoformat(),
            },
            headers=h_a,
        )
        assert r_ch_cached.status_code == 200
        assert r_ch_cached.json()["cache_hit"] is True

        # Same idempotency_key with different cutoff -> 409 IDEMPOTENCY_KEY_CONFLICT
        r_conflict = live_api_client.post(
            "/api/v1/ml/predictions/churn",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": (cutoff - timedelta(days=1)).isoformat(),
                "idempotency_key": "idem-churn-a1",
            },
            headers=h_a,
        )
        assert r_conflict.status_code == 409
        assert r_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

        # 2. Propensity & CLV inference + currency mismatch check
        r_pr = live_api_client.post(
            "/api/v1/ml/predictions/propensity",
            json={"customer_id": str(cust_a), "observation_cutoff": cutoff.isoformat()},
            headers=h_a,
        )
        assert r_pr.status_code == 200 and r_pr.json()["status"] == "OK"

        r_clv = live_api_client.post(
            "/api/v1/ml/predictions/clv",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": cutoff.isoformat(),
                "currency_code": "USD",
            },
            headers=h_a,
        )
        assert r_clv.status_code == 200 and r_clv.json()["status"] == "OK"
        assert r_clv.json()["outcomes"][0]["prediction"]["currency_code"] == "USD"

        r_cur_bad = live_api_client.post(
            "/api/v1/ml/predictions/clv",
            json={
                "customer_id": str(cust_a),
                "observation_cutoff": cutoff.isoformat(),
                "currency_code": "INR",
            },
            headers=h_a,
        )
        assert r_cur_bad.status_code == 422
        assert r_cur_bad.json()["error"]["code"] == "INVALID_CURRENCY"

        # 3. Batch inference: valid + no-history + cross-tenant customer + missing customer
        missing_cid = str(uuid.uuid4())
        r_batch = live_api_client.post(
            "/api/v1/ml/predictions/batch",
            json={
                "model_type": "churn_classification",
                "customer_ids": [str(cust_a), str(cust_no_hist), str(cust_b), missing_cid],
                "observation_cutoff": cutoff.isoformat(),
                "idempotency_key": "batch-key-1",
            },
            headers=h_a,
        )
        assert r_batch.status_code == 200, r_batch.text
        b_out = {o["customer_id"]: o for o in r_batch.json()["outcomes"]}
        assert b_out[str(cust_a)]["status"] == "OK"
        assert b_out[str(cust_no_hist)]["status"] == "INSUFFICIENT_DATA"
        assert b_out[str(cust_b)]["status"] == "CUSTOMER_INELIGIBLE"
        assert b_out[missing_cid]["status"] == "CUSTOMER_INELIGIBLE"

        # Batch size bound enforced (max=5)
        r_over = live_api_client.post(
            "/api/v1/ml/predictions/batch",
            json={
                "model_type": "churn_classification",
                "customer_ids": [str(uuid.uuid4()) for _ in range(6)],
            },
            headers=h_a,
        )
        assert r_over.status_code == 422

        # Single prediction GET: own org 200, cross-tenant 404
        assert (
            live_api_client.get(f"/api/v1/ml/predictions/{pred_id}", headers=h_a).status_code == 200
        )
        assert (
            live_api_client.get(f"/api/v1/ml/predictions/{pred_id}", headers=h_b).status_code == 404
        )

        # Direct RLS check under customer360_app
        with db_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_org_id', :org, true)"),
                {"org": str(org_b_id)},
            )
            assert conn.execute(text("SELECT COUNT(*) FROM customer_predictions")).scalar_one() == 0

        # 4. Concurrent duplicate idempotency requests produce exactly 1 row
        def _send_dup() -> Any:
            return live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={
                    "customer_id": str(cust_a),
                    "observation_cutoff": cutoff.isoformat(),
                    "idempotency_key": "concurrent-key-99",
                },
                headers=h_a,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(_send_dup) for _ in range(2)]
            results = [f.result() for f in futs]
        assert all(r.status_code == 200 for r in results)
        ids = {r.json()["outcomes"][0]["prediction"]["id"] for r in results}
        assert len(ids) == 1

        # 5. Tampered artifact detected BEFORE deserialization (evict cache first)
        clear_model_cache()
        art_path = tmp_path / refs["churn_classification"].storage_key
        orig_bytes = art_path.read_bytes()
        art_path.write_bytes(b"corrupted-model-bytes")
        r_tamper = live_api_client.post(
            "/api/v1/ml/predictions/churn",
            json={"customer_id": str(cust_a), "observation_cutoff": cutoff.isoformat()},
            headers=h_a,
        )
        assert r_tamper.status_code == 500
        assert r_tamper.json()["error"]["code"] == "ARTIFACT_INTEGRITY_FAILURE"
        art_path.write_bytes(orig_bytes)

        # 6. Retired model cannot be served even if previously cached
        assert (
            live_api_client.post(f"/api/v1/ml/models/{ch_m['id']}/retire", headers=h_a).status_code
            == 200
        )
        assert (
            live_api_client.post(
                "/api/v1/ml/predictions/churn",
                json={"customer_id": str(cust_a), "observation_cutoff": cutoff.isoformat()},
                headers=h_a,
            ).status_code
            == 503
        )
    finally:
        settings.ML_ARTIFACTS_DIR = prev_dir
        settings.ML_INFERENCE_MAX_BATCH_SIZE = prev_max
        clear_model_cache()


def test_stage6_inference_rbac_all_five_roles(
    live_api_client: TestClient,
    admin_engine: Engine,
    tmp_path: Path,
) -> None:
    clear_model_cache()
    settings: Settings = live_api_client.app.state.settings  # type: ignore[attr-defined]
    prev_dir = settings.ML_ARTIFACTS_DIR
    settings.ML_ARTIFACTS_DIR = str(tmp_path)
    try:
        auth = _register_org(live_api_client, "RBAC Inf", "rbac-inf", "rbac.inf@example.com")
        owner_tok = auth["access_token"]
        org_id = auth["active_organization"]["id"]
        admin_tok = _invite_login(
            live_api_client, owner_tok, org_id, "rbac-inf", "adm.inf@example.com", "ADMIN"
        )
        analyst_tok = _invite_login(
            live_api_client, owner_tok, org_id, "rbac-inf", "ana.inf@example.com", "ANALYST"
        )
        support_tok = _invite_login(
            live_api_client, owner_tok, org_id, "rbac-inf", "sup.inf@example.com", "SUPPORT_AGENT"
        )
        viewer_tok = _invite_login(
            live_api_client, owner_tok, org_id, "rbac-inf", "vie.inf@example.com", "VIEWER"
        )

        # No active model -> OWNER/ADMIN/ANALYST pass RBAC and hit 503; VIEWER/SUPPORT get 403!
        cid = str(uuid.uuid4())
        for tok in (owner_tok, admin_tok, analyst_tok):
            assert (
                live_api_client.post(
                    "/api/v1/ml/predictions/churn",
                    json={"customer_id": cid},
                    headers={"Authorization": f"Bearer {tok}"},
                ).status_code
                == 503
            )
        for tok in (viewer_tok, support_tok):
            assert (
                live_api_client.post(
                    "/api/v1/ml/predictions/churn",
                    json={"customer_id": cid},
                    headers={"Authorization": f"Bearer {tok}"},
                ).status_code
                == 403
            )
        # History read: OWNER/ADMIN/ANALYST/VIEWER pass RBAC (404 missing ID); SUPPORT gets 403
        missing = str(uuid.uuid4())
        for tok in (owner_tok, admin_tok, analyst_tok, viewer_tok):
            assert (
                live_api_client.get(
                    f"/api/v1/ml/predictions/{missing}",
                    headers={"Authorization": f"Bearer {tok}"},
                ).status_code
                == 404
            )
        assert (
            live_api_client.get(
                f"/api/v1/ml/predictions/{missing}",
                headers={"Authorization": f"Bearer {support_tok}"},
            ).status_code
            == 403
        )
    finally:
        settings.ML_ARTIFACTS_DIR = prev_dir
        clear_model_cache()


def test_stage6_batch_idempotency_conflicts_concurrency_and_cross_tenant(
    live_api_client: TestClient,
    admin_engine: Engine,
    tmp_path: Path,
) -> None:
    """Verify full logical batch-level idempotency (zero partial inserts on mismatch/race)."""
    clear_model_cache()
    settings: Settings = live_api_client.app.state.settings  # type: ignore[attr-defined]
    prev_dir = settings.ML_ARTIFACTS_DIR
    settings.ML_ARTIFACTS_DIR = str(tmp_path)
    try:
        org_a = _register_org(live_api_client, "BIdemp A", "bidemp-a", "bidempa@example.com")
        org_b = _register_org(live_api_client, "BIdemp B", "bidemp-b", "bidempb@example.com")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}
        org_a_id = uuid.UUID(org_a["active_organization"]["id"])
        org_b_id = uuid.UUID(org_b["active_organization"]["id"])

        cutoff = datetime(2026, 6, 1, tzinfo=UTC)
        src_a = _seed_source(admin_engine, org_a_id)
        src_b = _seed_source(admin_engine, org_b_id)
        c_a = _seed_customer(
            admin_engine, org_a_id, "A", first_seen_at=cutoff - timedelta(days=120)
        )
        c_b = _seed_customer(
            admin_engine, org_a_id, "B", first_seen_at=cutoff - timedelta(days=120)
        )
        c_c = _seed_customer(
            admin_engine, org_a_id, "C", first_seen_at=cutoff - timedelta(days=120)
        )
        c_orgb = _seed_customer(
            admin_engine, org_b_id, "OB", first_seen_at=cutoff - timedelta(days=120)
        )
        for c in (c_a, c_b, c_c):
            _seed_order_and_payment(
                admin_engine, org_a_id, c, src_a, Decimal("100.00"), cutoff - timedelta(days=15)
            )
        _seed_order_and_payment(
            admin_engine, org_b_id, c_orgb, src_b, Decimal("100.00"), cutoff - timedelta(days=15)
        )

        refs_a = _train_and_save_pipelines(tmp_path, org_a_id, cutoff)
        refs_b = _train_and_save_pipelines(tmp_path, org_b_id, cutoff)
        for mtype, cur in (
            ("churn_classification", None),
            ("purchase_propensity", None),
            ("value_regression", "USD"),
        ):
            _register_and_activate(
                live_api_client,
                h_a,
                model_type=mtype,
                version="v1",
                artifact_ref=refs_a[mtype],
                currency_code=cur,
            )
        _register_and_activate(
            live_api_client,
            h_b,
            model_type="churn_classification",
            version="v1",
            artifact_ref=refs_b["churn_classification"],
        )

        def _count_preds(oid: uuid.UUID) -> int:
            with admin_engine.connect() as conn:
                return int(
                    conn.execute(
                        text("SELECT COUNT(*) FROM customer_predictions WHERE organization_id=:o"),
                        {"o": oid},
                    ).scalar_one()
                )

        base_req = {
            "model_type": "churn_classification",
            "customer_ids": [str(c_a), str(c_b)],
            "observation_cutoff": cutoff.isoformat(),
            "horizon_days": 90,
            "currency_code": "USD",
            "idempotency_key": "batch-001",
        }

        # 1. Initial batch [A, B] persists exactly 2 rows
        r1 = live_api_client.post("/api/v1/ml/predictions/batch", json=base_req, headers=h_a)
        assert r1.status_code == 200, r1.text
        assert r1.json()["persisted_count"] == 2
        ids_orig = {o["customer_id"]: o["prediction"]["id"] for o in r1.json()["outcomes"]}
        assert _count_preds(org_a_id) == 2

        # 2. Exact replay (even reversed ordering [B, A] -> same canonical sorted set!)
        r_rep = live_api_client.post(
            "/api/v1/ml/predictions/batch",
            json={**base_req, "customer_ids": [str(c_b), str(c_a)]},
            headers=h_a,
        )
        assert r_rep.status_code == 200, r_rep.text
        assert r_rep.json()["persisted_count"] == 0
        assert r_rep.json()["replayed_count"] == 2
        ids_rep = {o["customer_id"]: o["prediction"]["id"] for o in r_rep.json()["outcomes"]}
        assert ids_rep == ids_orig
        assert all(o["replayed"] is True for o in r_rep.json()["outcomes"])
        assert _count_preds(org_a_id) == 2

        # 3. Conflicts: customer set [A, C], model_type, cutoff, horizon, currency -> ALL 409!
        for label, bad_payload in (
            ("different customer set", {**base_req, "customer_ids": [str(c_a), str(c_c)]}),
            ("different prediction type", {**base_req, "model_type": "purchase_propensity"}),
            (
                "different cutoff",
                {**base_req, "observation_cutoff": (cutoff - timedelta(days=1)).isoformat()},
            ),
            ("different horizon", {**base_req, "horizon_days": 60}),
            ("different currency", {**base_req, "currency_code": "INR"}),
        ):
            rc = live_api_client.post("/api/v1/ml/predictions/batch", json=bad_payload, headers=h_a)
            assert rc.status_code == 409, f"{label}: expected 409, got {rc.status_code} {rc.text}"
            assert rc.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"
            # ZERO partial persistence for C or any conflicting batch!
            assert _count_preds(org_a_id) == 2, f"{label} leaked partial predictions!"

        # 4. Cross-tenant isolation: Org B can reuse 'batch-001' independently!
        r_b = live_api_client.post(
            "/api/v1/ml/predictions/batch",
            json={**base_req, "customer_ids": [str(c_orgb)]},
            headers=h_b,
        )
        assert r_b.status_code == 200, r_b.text
        assert r_b.json()["persisted_count"] == 1
        assert _count_preds(org_b_id) == 1
        assert _count_preds(org_a_id) == 2

        # 5. Concurrent identical batch requests -> both 200, exact 2 rows persisted
        same_req = {**base_req, "idempotency_key": "batch-conc-same"}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            res_same = [
                f.result()
                for f in [
                    pool.submit(
                        live_api_client.post,
                        "/api/v1/ml/predictions/batch",
                        json=same_req,
                        headers=h_a,
                    )
                    for _ in range(2)
                ]
            ]
        assert all(r.status_code == 200 for r in res_same)
        assert sum(r.json()["persisted_count"] for r in res_same) == 2
        assert sum(r.json()["replayed_count"] for r in res_same) == 2
        assert _count_preds(org_a_id) == 4

        # 6. Concurrent conflicting requests ([A,B] vs [A,C]) -> one 200, one 409, 2 rows total
        req_ab = {
            **base_req,
            "idempotency_key": "batch-conc-conflict",
            "customer_ids": [str(c_a), str(c_b)],
        }
        req_ac = {
            **base_req,
            "idempotency_key": "batch-conc-conflict",
            "customer_ids": [str(c_a), str(c_c)],
        }
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(
                live_api_client.post, "/api/v1/ml/predictions/batch", json=req_ab, headers=h_a
            )
            f2 = pool.submit(
                live_api_client.post, "/api/v1/ml/predictions/batch", json=req_ac, headers=h_a
            )
            codes = sorted([f1.result().status_code, f2.result().status_code])
        assert codes == [200, 409], f"Expected [200, 409], got {codes}"
        assert _count_preds(org_a_id) == 6
    finally:
        settings.ML_ARTIFACTS_DIR = prev_dir
        clear_model_cache()
