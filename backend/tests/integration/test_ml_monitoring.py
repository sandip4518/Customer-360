"""Phase 7 Stage 7 backend tests: health, observability, drift, performance, events, RLS, RBAC."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.models.ml import MLMonitoringEvent


def _register_org(client: TestClient, name: str, slug: str, email: str) -> dict[str, Any]:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": name,
            "organization_slug": slug,
            "full_name": f"Owner {name}",
            "email": email,
            "password": "StrongPass!1234",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _invite_login(
    client: TestClient, owner_tok: str, org_id: str, slug: str, email: str, role: str
) -> str:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        headers={"Authorization": f"Bearer {owner_tok}"},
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


def _register_model(
    client: TestClient,
    headers: dict[str, str],
    *,
    model_type: str = "churn_classification",
    version: str = "mon-v1",
    currency_code: str | None = None,
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/ml/models",
        headers=headers,
        json={
            "model_type": model_type,
            "model_name": f"Mon {model_type}",
            "version": version,
            "algorithm": "LogisticRegression",
            "status": "trained",
            "dataset_provenance": "production",
            "dataset_reference": "ds-mon",
            "feature_schema_version": "v1.0.0",
            "feature_definitions_version": "v1.0.0",
            "currency_code": currency_code,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_monitoring_empty_state_telemetry_events_rls_and_date_validation(
    live_api_client: TestClient,
    admin_engine: Engine,
    db_engine: Engine,
) -> None:
    org_a = _register_org(live_api_client, "Mon A", "mon-a", "mona@example.com")
    org_b = _register_org(live_api_client, "Mon B", "mon-b", "monb@example.com")
    h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {org_b['access_token']}"}
    org_a_id = uuid.UUID(org_a["active_organization"]["id"])
    org_b_id = uuid.UUID(org_b["active_organization"]["id"])

    # Empty org -> 0 monitored models, 0 events
    assert live_api_client.get("/api/v1/ml/monitoring/models", headers=h_a).json()["total"] == 0
    assert live_api_client.get("/api/v1/ml/monitoring/events", headers=h_a).json()["total"] == 0

    m = _register_model(live_api_client, h_a)
    mid = uuid.UUID(m["id"])

    # Trained model with zero inference requests MUST be NOT_MONITORED (never HEALTHY!)
    h_resp = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/health", headers=h_a)
    assert h_resp.status_code == 200, h_resp.text
    assert h_resp.json()["health_status"] == "NOT_MONITORED"
    assert "artifact_key" not in h_resp.text

    # No baseline -> drift & performance truthfully return INSUFFICIENT_DATA
    dr = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/drift", headers=h_a)
    assert dr.status_code == 200 and dr.json()["overall_status"] == "INSUFFICIENT_DATA"

    pf = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/performance", headers=h_a)
    assert pf.status_code == 200 and pf.json()["status"] == "INSUFFICIENT_DATA"

    # Invalid date window & excessive span (>366 days) rejected with 422
    now = datetime.now(UTC)
    assert (
        live_api_client.get(
            f"/api/v1/ml/monitoring/models/{mid}/health",
            params={
                "window_start": now.isoformat(),
                "window_end": (now - timedelta(days=5)).isoformat(),
            },
            headers=h_a,
        ).status_code
        == 422
    )
    assert (
        live_api_client.get(
            f"/api/v1/ml/monitoring/models/{mid}/health",
            params={
                "window_start": (now - timedelta(days=500)).isoformat(),
                "window_end": now.isoformat(),
            },
            headers=h_a,
        ).status_code
        == 422
    )

    # Seed inference telemetry audit logs + predictions + one monitoring event
    cust_a = uuid.uuid4()
    ev_id = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                "VALUES (:id, :org, 'Mon Cust', 'active')"
            ),
            {"id": cust_a, "org": org_a_id},
        )
        for idx, lat in enumerate((25.0, 40.0, 55.0, 120.0)):
            conn.execute(
                text(
                    "INSERT INTO audit_logs (organization_id, action, resource_type, resource_id, "
                    "metadata_json, created_at) VALUES (:org, 'ml_inference.executed', 'ml_model', "
                    ":mid, CAST(:meta AS jsonb), :ts)"
                ),
                {
                    "org": org_a_id,
                    "mid": mid,
                    "meta": f'{{"model_type":"churn_classification","latency_ms":{lat}}}',
                    "ts": now - timedelta(minutes=10 - idx),
                },
            )
            conn.execute(
                text(
                    "INSERT INTO customer_predictions (organization_id, customer_id, model_id, "
                    "model_type, model_version, prediction_type, prediction_value, "
                    "prediction_probability, prediction_horizon_days, feature_schema_version, "
                    "predicted_at) VALUES (:org, :c, :mid, 'churn_classification', 'mon-v1', "
                    "'churn_probability', :v, :v, 90, 'v1.0.0', :ts)"
                ),
                {
                    "org": org_a_id,
                    "c": cust_a,
                    "mid": mid,
                    "v": Decimal("0.20") + Decimal("0.10") * idx,
                    "ts": now - timedelta(minutes=10 - idx),
                },
            )
        conn.execute(
            text(
                "INSERT INTO audit_logs (organization_id, action, resource_type, resource_id, "
                "metadata_json, created_at) VALUES (:org, 'ml_inference.unavailable', 'ml_model', "
                ":mid, CAST(:meta AS jsonb), :ts)"
            ),
            {
                "org": org_a_id,
                "mid": mid,
                "meta": (
                    '{"model_type":"churn_classification",'
                    '"status":"MODEL_UNAVAILABLE","latency_ms":10.0}'
                ),
                "ts": now - timedelta(minutes=1),
            },
        )
        conn.execute(
            text(
                "INSERT INTO ml_monitoring_events (id, organization_id, model_id, model_version, "
                "event_type, severity, resolution_status, summary_message, detected_at) "
                "VALUES (:id, :org, :mid, 'mon-v1', 'HIGH_INFERENCE_FAILURE_RATE', 'WARNING', "
                "'open', 'Elevated failure rate observed.', :ts)"
            ),
            {"id": ev_id, "org": org_a_id, "mid": mid, "ts": now},
        )

    # Verify telemetry aggregation & latency percentiles
    obs = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/predictions", headers=h_a)
    assert obs.status_code == 200, obs.text
    od = obs.json()
    assert od["request_count"] == 5
    assert od["success_count"] == 4
    assert od["failure_count"] == 1
    assert od["failure_rate"] == pytest.approx(0.2, abs=1e-4)
    assert od["persisted_prediction_count"] == 4
    assert od["horizon_breakdown"] == {"90": 4}
    assert od["latency"]["p95_ms"] is not None
    assert od["latency"]["p99_ms"] is not None
    assert od["distribution_drift_status"] == "INSUFFICIENT_DATA"

    h2 = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/health", headers=h_a).json()
    assert h2["health_status"] == "CRITICAL"  # 0.20 >= 0.15 critical failure rate
    assert h2["error_categories"] == {"MODEL_UNAVAILABLE": 1}
    assert h2["open_event_count"] == 1

    # Cross-tenant isolation across API & direct customer360_app forced RLS
    assert live_api_client.get("/api/v1/ml/monitoring/models", headers=h_b).json()["total"] == 0
    assert (
        live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/health", headers=h_b).status_code
        == 404
    )
    assert live_api_client.get("/api/v1/ml/monitoring/events", headers=h_b).json()["total"] == 0
    assert (
        live_api_client.get(f"/api/v1/ml/monitoring/events/{ev_id}", headers=h_b).status_code == 404
    )
    assert (
        live_api_client.patch(
            f"/api/v1/ml/monitoring/events/{ev_id}/status",
            json={"resolution_status": "resolved"},
            headers=h_b,
        ).status_code
        == 404
    )

    with db_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :org, true)"),
            {"org": str(org_b_id)},
        )
        assert conn.execute(text("SELECT COUNT(*) FROM ml_monitoring_events")).scalar_one() == 0
        with pytest.raises(DBAPIError):
            conn.execute(text("DELETE FROM ml_monitoring_events"))

    # Resolve event lifecycle & reject re-resolving
    res_ev = live_api_client.patch(
        f"/api/v1/ml/monitoring/events/{ev_id}/status",
        json={"resolution_status": "resolved"},
        headers=h_a,
    )
    assert res_ev.status_code == 200 and res_ev.json()["resolution_status"] == "resolved"
    assert res_ev.json()["resolved_at"] is not None
    assert (
        live_api_client.patch(
            f"/api/v1/ml/monitoring/events/{ev_id}/status",
            json={"resolution_status": "acknowledged"},
            headers=h_a,
        ).status_code
        == 409
    )

    # Confirm ORM class exported cleanly
    assert MLMonitoringEvent.__tablename__ == "ml_monitoring_events"


def test_monitoring_rbac_all_five_roles(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    auth = _register_org(live_api_client, "Mon RBAC", "mon-rbac", "monrbac@example.com")
    owner_tok = auth["access_token"]
    org_id = auth["active_organization"]["id"]
    admin_tok = _invite_login(
        live_api_client, owner_tok, org_id, "mon-rbac", "adm.mon@example.com", "ADMIN"
    )
    analyst_tok = _invite_login(
        live_api_client, owner_tok, org_id, "mon-rbac", "ana.mon@example.com", "ANALYST"
    )
    support_tok = _invite_login(
        live_api_client, owner_tok, org_id, "mon-rbac", "sup.mon@example.com", "SUPPORT_AGENT"
    )
    viewer_tok = _invite_login(
        live_api_client, owner_tok, org_id, "mon-rbac", "vie.mon@example.com", "VIEWER"
    )

    m = _register_model(live_api_client, {"Authorization": f"Bearer {owner_tok}"})
    ev_id = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ml_monitoring_events (id, organization_id, model_id, model_version, "
                "event_type, severity, resolution_status, summary_message) "
                "VALUES (:id, :org, :mid, 'mon-v1', 'DATA_DRIFT', 'WARNING', 'open', 'Drift test')"
            ),
            {"id": ev_id, "org": org_id, "mid": m["id"]},
        )

    # Reads: OWNER/ADMIN/ANALYST/VIEWER=200; SUPPORT_AGENT=403
    for tok in (owner_tok, admin_tok, analyst_tok, viewer_tok):
        assert (
            live_api_client.get(
                "/api/v1/ml/monitoring/models", headers={"Authorization": f"Bearer {tok}"}
            ).status_code
            == 200
        )
    assert (
        live_api_client.get(
            "/api/v1/ml/monitoring/models", headers={"Authorization": f"Bearer {support_tok}"}
        ).status_code
        == 403
    )

    # Event status mutation (ml:manage): OWNER/ADMIN allowed; ANALYST/VIEWER/SUPPORT=403
    for tok in (analyst_tok, viewer_tok, support_tok):
        assert (
            live_api_client.patch(
                f"/api/v1/ml/monitoring/events/{ev_id}/status",
                json={"resolution_status": "acknowledged"},
                headers={"Authorization": f"Bearer {tok}"},
            ).status_code
            == 403
        )
    assert (
        live_api_client.patch(
            f"/api/v1/ml/monitoring/events/{ev_id}/status",
            json={"resolution_status": "acknowledged"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 200
    )
