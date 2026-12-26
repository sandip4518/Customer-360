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

    # Extra/immutable fields rejected loudly (extra="forbid" -> 422)
    assert (
        live_api_client.patch(
            f"/api/v1/ml/monitoring/events/{ev_id}/status",
            json={"resolution_status": "resolved", "organization_id": str(uuid.uuid4())},
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 422
    )


def test_monitoring_failed_telemetry_composite_fk_and_canonical_dedup(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """Verify ml_inference.failed denominator, composite FK, and canonical dedup."""
    from sqlalchemy.exc import IntegrityError

    org_a = _register_org(live_api_client, "Audit A", "audit-a", "audita@example.com")
    org_b = _register_org(live_api_client, "Audit B", "audit-b", "auditb@example.com")
    h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    org_a_id = uuid.UUID(org_a["active_organization"]["id"])
    org_b_id = uuid.UUID(org_b["active_organization"]["id"])

    m = _register_model(live_api_client, h_a, version="aud-v1")
    mid = uuid.UUID(m["id"])
    now = datetime.now(UTC)

    # 1. Composite FK blocks inserting an Org A event referencing Org B model (via admin)
    m_b = _register_model(
        live_api_client, {"Authorization": f"Bearer {org_b['access_token']}"}, version="aud-b1"
    )
    with pytest.raises(IntegrityError), admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ml_monitoring_events (organization_id, model_id, model_version, "
                "event_type, severity, resolution_status, summary_message) "
                "VALUES (:org, :mid, 'bad', 'DATA_DRIFT', 'WARNING', 'open', 'Cross-org FK')"
            ),
            {"org": org_a_id, "mid": uuid.UUID(m_b["id"])},
        )

    # 2. Seed 1 executed + 1 unavailable + 1 failed -> total 3, failure_count=2, rate=2/3
    with admin_engine.begin() as conn:
        for action, meta in (
            ("ml_inference.executed", '{"model_type":"churn_classification","latency_ms":20.0}'),
            (
                "ml_inference.unavailable",
                '{"model_type":"churn_classification","status":"MODEL_UNAVAILABLE","latency_ms":5.0}',
            ),
            (
                "ml_inference.failed",
                '{"model_type":"churn_classification","status":"FEATURE_SCHEMA_MISMATCH","latency_ms":8.0}',
            ),
        ):
            conn.execute(
                text(
                    "INSERT INTO audit_logs (organization_id, action, resource_type, resource_id, "
                    "metadata_json, created_at) VALUES (:org, :act, 'ml_model', :mid, "
                    "CAST(:meta AS jsonb), :ts)"
                ),
                {"org": org_a_id, "act": action, "mid": mid, "meta": meta, "ts": now},
            )

    obs = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/predictions", headers=h_a).json()
    assert obs["request_count"] == 3
    assert obs["success_count"] == 1
    assert obs["failure_count"] == 2
    assert obs["failure_rate"] == pytest.approx(2.0 / 3.0, abs=1e-4)

    h = live_api_client.get(f"/api/v1/ml/monitoring/models/{mid}/health", headers=h_a).json()
    assert h["error_categories"] == {"MODEL_UNAVAILABLE": 1, "FEATURE_SCHEMA_MISMATCH": 1}

    # 3. Post-prediction merge: canonical + merged stub predictions deduplicate to 1 customer
    cust_canon = uuid.uuid4()
    cust_stub = uuid.uuid4()
    src_id = uuid.uuid4()
    t0 = now - timedelta(days=100)
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, system_type, "
                "is_active) VALUES (:id, :org, 'crm-aud', 'CRM', 'crm', true)"
            ),
            {"id": src_id, "org": org_a_id},
        )
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                "first_seen_at) VALUES (:id, :org, 'Canon', 'active', :fs)"
            ),
            {"id": cust_canon, "org": org_a_id, "fs": t0 - timedelta(days=30)},
        )
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                "merged_into_customer_id, first_seen_at) "
                "VALUES (:id, :org, 'Stub', 'merged', :target, :fs)"
            ),
            {"id": cust_stub, "org": org_a_id, "target": cust_canon, "fs": t0 - timedelta(days=40)},
        )
        oid = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO orders (id, organization_id, customer_id, source_system_id, "
                "external_order_id, order_status, currency_code, subtotal_amount, discount_amount, "
                "tax_amount, total_amount, ordered_at) "
                "VALUES (:id, :org, :c, :s, 'ord-1', 'paid', 'USD', 50, 0, 0, 50, :ts)"
            ),
            {
                "id": oid,
                "org": org_a_id,
                "c": cust_canon,
                "s": src_id,
                "ts": t0 - timedelta(days=5),
            },
        )
        for cid, prob, hdays in (
            (cust_canon, "0.20", 90),
            (cust_stub, "0.80", 90),
            (cust_canon, "0.50", 30),
        ):
            conn.execute(
                text(
                    "INSERT INTO customer_predictions (organization_id, customer_id, model_id, "
                    "model_type, model_version, prediction_type, prediction_value, "
                    "prediction_probability, prediction_horizon_days, feature_schema_version, "
                    "predicted_at) VALUES (:org, :c, :mid, 'churn_classification', 'aud-v1', "
                    "'churn_probability', :p, :p, :h, 'v1.0.0', :ts)"
                ),
                {"org": org_a_id, "c": cid, "mid": mid, "p": Decimal(prob), "h": hdays, "ts": t0},
            )

    # Complete follow-up, min_performance_samples=20 -> INSUFFICIENT_DATA, exact sample_count=1
    pf = live_api_client.get(
        f"/api/v1/ml/monitoring/models/{mid}/performance",
        params={
            "window_start": (t0 - timedelta(days=1)).isoformat(),
            "window_end": t0.isoformat(),
            "data_available_through": (t0 + timedelta(days=95)).isoformat(),
        },
        headers=h_a,
    ).json()
    assert pf["is_follow_up_complete"] is True
    assert pf["sample_count"] == 1
    assert pf["status"] == "INSUFFICIENT_DATA"
    _ = org_b_id


def test_performance_preserves_original_cutoff_and_cohort_horizon(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """API must evaluate predictions against their OWN stored cutoff, never query window_end."""
    org = _register_org(live_api_client, "Temp A", "temp-a", "tempa@example.com")
    headers = {"Authorization": f"Bearer {org['access_token']}"}
    org_id = uuid.UUID(org["active_organization"]["id"])
    m = _register_model(
        live_api_client, headers, model_type="value_regression", currency_code="USD"
    )
    mid = uuid.UUID(m["id"])

    t1 = datetime(2026, 3, 1, tzinfo=UTC)
    t2 = datetime(2026, 4, 15, tzinfo=UTC)
    src_id = uuid.uuid4()
    c1 = uuid.uuid4()
    c2 = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, system_type, "
                "is_active) VALUES (:id, :org, 'crm-tmp', 'CRM', 'crm', true)"
            ),
            {"id": src_id, "org": org_id},
        )
        for cid, name in ((c1, "Cust1"), (c2, "Cust2")):
            conn.execute(
                text(
                    "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                    "first_seen_at) VALUES (:id, :org, :n, 'active', :fs)"
                ),
                {"id": cid, "org": org_id, "n": name, "fs": t1 - timedelta(days=90)},
            )
            o0 = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO orders (id, organization_id, customer_id, source_system_id, "
                    "external_order_id, order_status, currency_code, subtotal_amount, "
                    "discount_amount, tax_amount, total_amount, ordered_at) "
                    "VALUES (:id, :org, :c, :s, :ext, 'paid', 'USD', 50, 0, 0, 50, :ts)"
                ),
                {
                    "id": o0,
                    "org": org_id,
                    "c": cid,
                    "s": src_id,
                    "ext": f"o0-{o0.hex[:6]}",
                    "ts": t1 - timedelta(days=10),
                },
            )
        # c1 prediction at cutoff=2026-03-01 (horizon=90d) even though query window_end=2026-04-15!
        conn.execute(
            text(
                "INSERT INTO customer_predictions (organization_id, customer_id, model_id, "
                "model_type, model_version, prediction_type, prediction_value, currency_code, "
                "prediction_horizon_days, feature_schema_version, prediction_metadata_json, "
                "predicted_at) VALUES (:org, :c, :mid, 'value_regression', 'mon-v1', "
                "'predicted_clv', 125.00, 'USD', 90, 'v1.0.0', CAST(:meta AS jsonb), :pts)"
            ),
            {
                "org": org_id,
                "c": c1,
                "mid": mid,
                "meta": f'{{"observation_cutoff":"{t1.isoformat()}"}}',
                "pts": t1 + timedelta(days=1),
            },
        )
        # c2 older prediction with DIFFERENT horizon (30d) -> excluded from 90d locked cohort
        conn.execute(
            text(
                "INSERT INTO customer_predictions (organization_id, customer_id, model_id, "
                "model_type, model_version, prediction_type, prediction_value, currency_code, "
                "prediction_horizon_days, feature_schema_version, prediction_metadata_json, "
                "predicted_at) VALUES (:org, :c, :mid, 'value_regression', 'mon-v1', "
                "'predicted_clv', 10.00, 'USD', 30, 'v1.0.0', CAST(:meta AS jsonb), :pts)"
            ),
            {
                "org": org_id,
                "c": c2,
                "mid": mid,
                "meta": f'{{"observation_cutoff":"{t1.isoformat()}"}}',
                "pts": t1,
            },
        )

    # Query window extends to 2026-04-15, yet evaluation window MUST stay [2026-03-01, 2026-05-30]!
    pf = live_api_client.get(
        f"/api/v1/ml/monitoring/models/{mid}/performance",
        params={
            "window_start": (t1 - timedelta(days=1)).isoformat(),
            "window_end": t2.isoformat(),
            "data_available_through": datetime(2026, 6, 15, tzinfo=UTC).isoformat(),
            "currency_code": "USD",
        },
        headers=headers,
    ).json()
    assert pf["evaluation_window_start"].startswith("2026-03-01")
    assert pf["evaluation_window_end"].startswith("2026-05-30")
    assert pf["is_follow_up_complete"] is True
    assert pf["sample_count"] == 1  # c2 (30d horizon) excluded from locked 90d cohort!

    # Incomplete follow-up (1 day before 2026-05-30) -> NOT matured, sample_count=0
    pf_inc = live_api_client.get(
        f"/api/v1/ml/monitoring/models/{mid}/performance",
        params={
            "window_start": (t1 - timedelta(days=1)).isoformat(),
            "window_end": t2.isoformat(),
            "data_available_through": datetime(2026, 5, 29, tzinfo=UTC).isoformat(),
            "currency_code": "USD",
        },
        headers=headers,
    ).json()
    assert pf_inc["is_follow_up_complete"] is False
    assert pf_inc["sample_count"] == 0
    assert pf_inc["status"] == "INSUFFICIENT_DATA"
