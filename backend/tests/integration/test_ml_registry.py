"""Comprehensive Phase 7 Stage 5 tests: registry, lifecycle, RLS, RBAC, predictions, segments."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.exceptions import ValidationAppError
from app.models.ml import MLModel
from app.services.ml_registry_service import (
    ALLOWED_MODEL_TRANSITIONS,
    verify_registry_artifact_integrity,
)

NOW_ISO = datetime(2026, 12, 25, 10, 0, 0, tzinfo=UTC).isoformat()


def _register_org(
    client: TestClient,
    *,
    org_name: str,
    slug: str,
    email: str,
    password: str = "StrongPass!1234",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": org_name,
            "organization_slug": slug,
            "full_name": f"Owner {org_name}",
            "email": email,
            "password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _invite_login(
    client: TestClient,
    *,
    owner_token: str,
    org_id: str,
    org_slug: str,
    email: str,
    role: str,
    password: str = "StrongPass!1234",
) -> str:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": email, "role": role},
    )
    assert inv.status_code == 201, inv.text
    acc = client.post(
        "/api/v1/invitations/accept",
        json={"token": inv.json()["invitation_token"], "full_name": role, "password": password},
    )
    assert acc.status_code == 200, acc.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "organization_slug": org_slug},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _seed_customer(admin_engine: Engine, org_id: uuid.UUID, name: str) -> uuid.UUID:
    cid = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                "VALUES (:id, :org, :name, 'active')"
            ),
            {"id": cid, "org": org_id, "name": name},
        )
    return cid


def _model_payload(
    *,
    model_type: str = "churn_classification",
    version: str = "v1.0.0",
    provenance: str = "production",
    status: str = "not_started",
    currency_code: str | None = None,
    artifact: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "model_type": model_type,
        "model_name": f"Test {model_type}",
        "version": version,
        "algorithm": "LogisticRegression",
        "status": status,
        "dataset_provenance": provenance,
        "dataset_reference": "ds-test-ref",
        "feature_schema_version": "v1.0.0",
        "feature_definitions_version": "v1.0.0",
        "label_definition_version": "v1.0.0",
        "currency_code": currency_code,
        "hyperparameters": {"class_weight": "balanced"},
        "evaluation_metrics": {},
        "artifact": artifact,
    }


def test_ml_lifecycle_parity_and_atomic_activation(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    auth = _register_org(
        live_api_client, org_name="ML Org", slug="ml-org", email="ml.owner@example.com"
    )
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    org_id = auth["active_organization"]["id"]

    # Confirm exact lifecycle transition sets match Stage 2 contract
    assert ALLOWED_MODEL_TRANSITIONS["retired"] == frozenset()
    assert "trained" in ALLOWED_MODEL_TRANSITIONS["training"]
    assert "trained" not in ALLOWED_MODEL_TRANSITIONS["not_started"]

    # 1. Register v1 (production) and duplicate version rejected (409)
    r1 = live_api_client.post(
        "/api/v1/ml/models", json=_model_payload(version="v1"), headers=headers
    )
    assert r1.status_code == 201, r1.text
    m1_id = r1.json()["id"]
    assert r1.json()["is_active"] is False
    assert "artifact_key" not in r1.json()  # never leaks server path!

    dup = live_api_client.post(
        "/api/v1/ml/models", json=_model_payload(version="v1"), headers=headers
    )
    assert dup.status_code == 409

    # 2. Cannot activate not_started, insufficient_data, failed, or synthetic_test
    assert (
        live_api_client.post(f"/api/v1/ml/models/{m1_id}/activate", headers=headers).status_code
        == 409
    )
    syn = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(version="v-syn", provenance="synthetic_test", status="trained"),
        headers=headers,
    )
    assert syn.status_code == 201
    syn_act = live_api_client.post(
        f"/api/v1/ml/models/{syn.json()['id']}/activate", headers=headers
    )
    assert syn_act.status_code == 409
    assert syn_act.json()["error"]["code"] == "SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN"

    # 3. Invalid transition rejected (not_started -> trained directly)
    bad_tr = live_api_client.patch(
        f"/api/v1/ml/models/{m1_id}/status",
        json={"target_status": "trained"},
        headers=headers,
    )
    assert bad_tr.status_code == 409

    # 4. Valid lifecycle: not_started -> training -> trained -> active
    assert (
        live_api_client.patch(
            f"/api/v1/ml/models/{m1_id}/status",
            json={"target_status": "training"},
            headers=headers,
        ).status_code
        == 200
    )
    tr_ok = live_api_client.patch(
        f"/api/v1/ml/models/{m1_id}/status",
        json={
            "target_status": "trained",
            "training_sample_count": 100,
            "validation_sample_count": 30,
            "evaluation_metrics": {"pr_auc": None, "note": "test-only"},
        },
        headers=headers,
    )
    assert tr_ok.status_code == 200
    assert tr_ok.json()["trained_at"] is not None

    act1 = live_api_client.post(f"/api/v1/ml/models/{m1_id}/activate", headers=headers)
    assert act1.status_code == 200
    assert act1.json()["is_active"] is True

    # 5. Atomic promotion: activate v2 -> v1 automatically deactivated
    r2 = live_api_client.post(
        "/api/v1/ml/models", json=_model_payload(version="v2", status="trained"), headers=headers
    )
    assert r2.status_code == 201
    m2_id = r2.json()["id"]
    act2 = live_api_client.post(f"/api/v1/ml/models/{m2_id}/activate", headers=headers)
    assert act2.status_code == 200
    assert act2.json()["is_active"] is True

    m1_after = live_api_client.get(f"/api/v1/ml/models/{m1_id}", headers=headers).json()
    assert m1_after["is_active"] is False

    active = live_api_client.get(
        "/api/v1/ml/models/active/churn_classification", headers=headers
    ).json()
    assert active["id"] == m2_id

    # 6. Retire v2 -> deactivated, cannot reactivate
    ret = live_api_client.post(f"/api/v1/ml/models/{m2_id}/retire", headers=headers)
    assert ret.status_code == 200
    assert ret.json()["status"] == "retired"
    assert ret.json()["is_active"] is False
    assert (
        live_api_client.post(f"/api/v1/ml/models/{m2_id}/activate", headers=headers).status_code
        == 409
    )

    # 7. Evaluation endpoint & audit log trail verified
    ev = live_api_client.get(f"/api/v1/ml/models/{m1_id}/evaluation", headers=headers)
    assert ev.status_code == 200
    assert ev.json()["training_sample_count"] == 100
    assert ev.json()["evaluation_metrics"]["pr_auc"] is None

    with admin_engine.connect() as conn:
        actions = {
            r[0]
            for r in conn.execute(
                text("SELECT action FROM audit_logs WHERE organization_id = :org"),
                {"org": org_id},
            ).fetchall()
        }
    assert {
        "ml_model.registered",
        "ml_model.transitioned",
        "ml_model.activated",
        "ml_model.deactivated",
        "ml_model.retired",
    }.issubset(actions)


def test_predictions_segments_idempotency_and_db_constraints(
    live_api_client: TestClient,
    admin_engine: Engine,
    db_engine: Engine,
) -> None:
    org_a = _register_org(live_api_client, org_name="Org A", slug="org-a-ml", email="a@example.com")
    org_b = _register_org(live_api_client, org_name="Org B", slug="org-b-ml", email="b@example.com")
    h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {org_b['access_token']}"}
    org_a_id = uuid.UUID(org_a["active_organization"]["id"])
    org_b_id = uuid.UUID(org_b["active_organization"]["id"])
    cust_a = _seed_customer(admin_engine, org_a_id, "Alice A")
    cust_b = _seed_customer(admin_engine, org_b_id, "Bob B")

    # Register CLV model (currency required) + churn + 2 segmentation snapshots
    clv_bad = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(model_type="value_regression", version="clv-1"),
        headers=h_a,
    )
    assert clv_bad.status_code == 422

    churn_m = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(model_type="churn_classification", version="ch-1", status="trained"),
        headers=h_a,
    ).json()
    clv_m = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(
            model_type="value_regression", version="clv-1", status="trained", currency_code="USD"
        ),
        headers=h_a,
    ).json()
    seg_m1 = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(model_type="kmeans_segmentation", version="seg-1", status="trained"),
        headers=h_a,
    ).json()
    seg_m2 = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(model_type="kmeans_segmentation", version="seg-2", status="trained"),
        headers=h_a,
    ).json()

    # Predictions: valid + idempotent replay + currency/prob/cross-tenant rejection
    p_resp = live_api_client.post(
        "/api/v1/ml/predictions",
        json={
            "items": [
                {
                    "customer_id": str(cust_a),
                    "model_id": churn_m["id"],
                    "prediction_type": "churn_probability",
                    "prediction_value": "0.6200",
                    "prediction_probability": "0.62000",
                    "prediction_horizon_days": 90,
                    "feature_schema_version": "v1.0.0",
                    "idempotency_key": "idem-ch-1",
                    "predicted_at": NOW_ISO,
                }
            ]
        },
        headers=h_a,
    )
    assert p_resp.status_code == 201, p_resp.text
    p_id = p_resp.json()[0]["id"]

    # Replay same idempotency_key returns existing row without duplicating
    p_replay = live_api_client.post(
        "/api/v1/ml/predictions",
        json={
            "items": [
                {
                    "customer_id": str(cust_a),
                    "model_id": churn_m["id"],
                    "prediction_type": "churn_probability",
                    "prediction_value": "0.6200",
                    "prediction_probability": "0.62000",
                    "prediction_horizon_days": 90,
                    "feature_schema_version": "v1.0.0",
                    "idempotency_key": "idem-ch-1",
                    "predicted_at": NOW_ISO,
                }
            ]
        },
        headers=h_a,
    )
    assert p_replay.status_code == 201
    assert p_replay.json()[0]["id"] == p_id

    # Invalid probability > 1 rejected
    assert (
        live_api_client.post(
            "/api/v1/ml/predictions",
            json={
                "items": [
                    {
                        "customer_id": str(cust_a),
                        "model_id": churn_m["id"],
                        "prediction_type": "churn_probability",
                        "prediction_value": "1.5",
                        "prediction_probability": "1.5",
                        "feature_schema_version": "v1.0.0",
                        "predicted_at": NOW_ISO,
                    }
                ]
            },
            headers=h_a,
        ).status_code
        == 422
    )

    # CLV currency mismatch rejected
    assert (
        live_api_client.post(
            "/api/v1/ml/predictions",
            json={
                "items": [
                    {
                        "customer_id": str(cust_a),
                        "model_id": clv_m["id"],
                        "prediction_type": "predicted_clv",
                        "prediction_value": "250.00",
                        "currency_code": "INR",
                        "feature_schema_version": "v1.0.0",
                        "predicted_at": NOW_ISO,
                    }
                ]
            },
            headers=h_a,
        ).status_code
        == 422
    )

    # Cross-tenant customer rejected
    assert (
        live_api_client.post(
            "/api/v1/ml/predictions",
            json={
                "items": [
                    {
                        "customer_id": str(cust_b),
                        "model_id": churn_m["id"],
                        "prediction_type": "churn_probability",
                        "prediction_value": "0.3",
                        "prediction_probability": "0.3",
                        "feature_schema_version": "v1.0.0",
                        "predicted_at": NOW_ISO,
                    }
                ]
            },
            headers=h_a,
        ).status_code
        == 404
    )

    # Segment snapshots: customer allowed to change cluster across different model versions
    s1 = live_api_client.post(
        "/api/v1/ml/segments/snapshots",
        json={
            "model_id": seg_m1["id"],
            "segments": [
                {"segment_key": "cluster_0", "segment_profile": {"size": 1}},
                {"segment_key": "cluster_1", "segment_profile": {"size": 0}},
            ],
            "members": [{"segment_key": "cluster_0", "customer_id": str(cust_a)}],
        },
        headers=h_a,
    )
    assert s1.status_code == 201, s1.text
    s2 = live_api_client.post(
        "/api/v1/ml/segments/snapshots",
        json={
            "model_id": seg_m2["id"],
            "segments": [{"segment_key": "cluster_1", "segment_profile": {"size": 1}}],
            "members": [{"segment_key": "cluster_1", "customer_id": str(cust_a)}],
        },
        headers=h_a,
    )
    assert s2.status_code == 201, s2.text

    # Cross-tenant visibility under API + forced RLS under restricted customer360_app
    assert live_api_client.get("/api/v1/ml/models", headers=h_b).json()["total"] == 0
    assert live_api_client.get("/api/v1/ml/predictions", headers=h_b).json()["total"] == 0
    assert live_api_client.get("/api/v1/ml/segments", headers=h_b).json()["total"] == 0
    assert live_api_client.get(f"/api/v1/ml/models/{churn_m['id']}", headers=h_b).status_code == 404
    assert (
        live_api_client.post(f"/api/v1/ml/models/{churn_m['id']}/activate", headers=h_b).status_code
        == 404
    )

    # Direct DB RLS check using restricted runtime role customer360_app
    with db_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :org, true)"),
            {"org": str(org_b_id)},
        )
        assert conn.execute(text("SELECT COUNT(*) FROM ml_models")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM customer_predictions")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM customer_segments")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM customer_segment_members")).scalar_one() == 0
        # Runtime role has NO UPDATE privilege on append-only customer_predictions!
        with pytest.raises(DBAPIError):
            conn.execute(text("UPDATE customer_predictions SET prediction_value = 0"))

    # DB CHECK constraint blocks synthetic model active flag even via admin engine
    with pytest.raises(IntegrityError), admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ml_models (organization_id, model_type, model_name, version, "
                "algorithm, status, is_active, dataset_provenance, dataset_reference, "
                "feature_schema_version, feature_definitions_version, activated_at) VALUES "
                "(:org, 'churn_classification', 'Bad', 'bad-syn', 'LR', 'trained', true, "
                "'synthetic_test', 'ref', 'v1.0.0', 'v1.0.0', now())"
            ),
            {"org": org_a_id},
        )


def test_ml_rbac_matrix_all_five_roles(live_api_client: TestClient) -> None:
    auth = _register_org(
        live_api_client, org_name="RBAC ML", slug="rbac-ml", email="owner.rbac@example.com"
    )
    owner_tok = auth["access_token"]
    org_id = auth["active_organization"]["id"]

    admin_tok = _invite_login(
        live_api_client,
        owner_token=owner_tok,
        org_id=org_id,
        org_slug="rbac-ml",
        email="adm@example.com",
        role="ADMIN",
    )
    analyst_tok = _invite_login(
        live_api_client,
        owner_token=owner_tok,
        org_id=org_id,
        org_slug="rbac-ml",
        email="ana@example.com",
        role="ANALYST",
    )
    support_tok = _invite_login(
        live_api_client,
        owner_token=owner_tok,
        org_id=org_id,
        org_slug="rbac-ml",
        email="sup@example.com",
        role="SUPPORT_AGENT",
    )
    viewer_tok = _invite_login(
        live_api_client,
        owner_token=owner_tok,
        org_id=org_id,
        org_slug="rbac-ml",
        email="vie@example.com",
        role="VIEWER",
    )

    # Read: OWNER/ADMIN/ANALYST/VIEWER=200; SUPPORT_AGENT=403
    for tok in (owner_tok, admin_tok, analyst_tok, viewer_tok):
        assert (
            live_api_client.get(
                "/api/v1/ml/models", headers={"Authorization": f"Bearer {tok}"}
            ).status_code
            == 200
        )
    assert (
        live_api_client.get(
            "/api/v1/ml/models", headers={"Authorization": f"Bearer {support_tok}"}
        ).status_code
        == 403
    )

    # Train/register: OWNER/ADMIN/ANALYST=201; VIEWER/SUPPORT_AGENT=403
    m_res = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(version="ana-1", status="trained"),
        headers={"Authorization": f"Bearer {analyst_tok}"},
    )
    assert m_res.status_code == 201
    mid = m_res.json()["id"]
    for tok in (viewer_tok, support_tok):
        assert (
            live_api_client.post(
                "/api/v1/ml/models",
                json=_model_payload(version=f"deny-{uuid.uuid4().hex[:6]}"),
                headers={"Authorization": f"Bearer {tok}"},
            ).status_code
            == 403
        )

    # Manage (activate/retire): OWNER/ADMIN=200; ANALYST/VIEWER/SUPPORT_AGENT=403
    for tok in (analyst_tok, viewer_tok, support_tok):
        assert (
            live_api_client.post(
                f"/api/v1/ml/models/{mid}/activate",
                headers={"Authorization": f"Bearer {tok}"},
            ).status_code
            == 403
        )
    assert (
        live_api_client.post(
            f"/api/v1/ml/models/{mid}/activate",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 200
    )


def test_registry_artifact_integrity_helper(tmp_path: Path) -> None:
    org_id = uuid.uuid4()
    model_id = uuid.uuid4()
    key = f"{org_id}/churn_classification/{model_id}.joblib"
    dest = tmp_path / key
    dest.parent.mkdir(parents=True)
    content = b"trusted-artifact-bytes"
    dest.write_bytes(content)
    sha = hashlib.sha256(content).hexdigest()

    row = MLModel(
        id=model_id,
        organization_id=org_id,
        artifact_key=key,
        artifact_checksum_sha256=sha,
        artifact_size_bytes=len(content),
        serializer="joblib",
    )
    assert verify_registry_artifact_integrity(tmp_path, organization_id=org_id, model=row) is True

    # Tampered file rejected
    dest.write_bytes(b"corrupted")
    with pytest.raises(ValidationAppError, match="SHA-256"):
        verify_registry_artifact_integrity(tmp_path, organization_id=org_id, model=row)


def test_atomic_activation_rollback_preserves_previous_active(
    live_api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If activation fails after deactivation flush, v1 must stay active and v2 inactive."""
    from app.services import ml_registry_service

    auth = _register_org(
        live_api_client,
        org_name="Rollback Org",
        slug="rollback-org",
        email="rb.owner@example.com",
    )
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    v1 = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(version="v1", status="trained"),
        headers=headers,
    ).json()
    v2 = live_api_client.post(
        "/api/v1/ml/models",
        json=_model_payload(version="v2", status="trained"),
        headers=headers,
    ).json()

    assert (
        live_api_client.post(f"/api/v1/ml/models/{v1['id']}/activate", headers=headers).status_code
        == 200
    )

    real_record_audit = ml_registry_service.record_audit_event

    def _fail_on_activate(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("action") == "ml_model.activated":
            raise RuntimeError("simulated failure after deactivate flush")
        return real_record_audit(*args, **kwargs)

    monkeypatch.setattr(ml_registry_service, "record_audit_event", _fail_on_activate)

    resp = live_api_client.post(f"/api/v1/ml/models/{v2['id']}/activate", headers=headers)
    assert resp.status_code == 500

    monkeypatch.setattr(ml_registry_service, "record_audit_event", real_record_audit)

    v1_after = live_api_client.get(f"/api/v1/ml/models/{v1['id']}", headers=headers).json()
    v2_after = live_api_client.get(f"/api/v1/ml/models/{v2['id']}", headers=headers).json()
    active = live_api_client.get(
        "/api/v1/ml/models/active/churn_classification", headers=headers
    ).json()
    assert v1_after["is_active"] is True
    assert v2_after["is_active"] is False
    assert active["id"] == v1["id"]
