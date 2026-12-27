"""Targeted Phase 8 Stage 2 acceptance correction tests (Corrections A & B).

Covers:
- Correction A: Snapshot retirement vs actual customer membership removal semantics across
  retained customers, unchanged snapshots, failed refresh rollback, and static remove/re-add.
- Correction B: Isolated test-only ML K-Means refresh orchestration with a real fitted sklearn
  Pipeline while preserving strict production eligibility checks on live API routes and
  `resolve_and_load_production_model`. Never inserts synthetic `production` ML models.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from customer360_ml.contracts.status import DatasetProvenance
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.features.dataset_builder import build_segmentation_dataset
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.preprocessing.pipelines import build_numeric_preprocessor, dataset_to_matrix
from customer360_ml.segmentation.kmeans import predict_kmeans_segments
from fastapi.testclient import TestClient
from sklearn.cluster import KMeans
from sklearn.pipeline import Pipeline
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.core.permissions import RoleName, permissions_for_role
from app.db.tenant import set_security_context
from app.main import create_app
from app.models.ml import CustomerSegment, CustomerSegmentMember, MLModel
from app.schemas.segments import SegmentRefreshRequest
from app.services import segment_service
from app.services.authorization import TenantPrincipal
from app.services.ml_model_loader import (
    LoadedProductionModel,
    ModelLoadFailure,
    resolve_and_load_production_model,
)
from app.services.segment_service import refresh_segment


def _cleanup_orgs(admin_engine: Engine, org_ids: list[uuid.UUID]) -> None:
    with admin_engine.begin() as conn:
        for oid in org_ids:
            for tbl in (
                "customer_segment_members",
                "customer_segments",
                "customer_predictions",
                "ml_monitoring_events",
                "ml_models",
                "transactions",
                "order_items",
                "orders",
                "customer_merge_history",
                "identity_match_reviews",
                "customer_identifiers",
                "ingestion_records",
                "ingestion_batches",
                "customers",
                "source_systems",
                "audit_logs",
                "organization_invitations",
                "user_roles",
                "organization_memberships",
            ):
                conn.execute(text(f"DELETE FROM {tbl} WHERE organization_id = :org"), {"org": oid})
            conn.execute(text("DELETE FROM organizations WHERE id = :org"), {"org": oid})


def _register_org(client: TestClient, *, slug: str, email: str, name: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"Owner {name}",
            "password": "StrongPassword!1234",
            "organization_name": name,
            "organization_slug": slug,
            "default_currency": "USD",
            "timezone": "UTC",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _insert_customer(
    admin_engine: Engine,
    *,
    org_id: uuid.UUID,
    cid: uuid.UUID,
    name: str,
    city: str,
    status: str = "active",
    merged_into: uuid.UUID | None = None,
    first_seen_at: datetime,
) -> None:
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers "
                "(id, organization_id, full_name, city, country_code, lifecycle_status, "
                "merged_into_customer_id, first_seen_at, last_activity_at) "
                "VALUES (:id, :org, :name, :city, 'US', :st, :mi, :fs, :fs)"
            ),
            {
                "id": cid,
                "org": org_id,
                "name": name,
                "city": city,
                "st": status,
                "mi": merged_into,
                "fs": first_seen_at,
            },
        )


def _insert_order_and_payment(
    admin_engine: Engine,
    *,
    org_id: uuid.UUID,
    src_id: uuid.UUID,
    cid: uuid.UUID,
    ext_id: str,
    amount: Decimal,
    occurred_at: datetime,
    currency: str = "USD",
) -> None:
    oid = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO orders "
                "(id, organization_id, customer_id, source_system_id, external_order_id, "
                "order_status, currency_code, total_amount, ordered_at) "
                "VALUES (:id, :org, :cid, :src, :ext, 'paid', :cur, :amt, :ts)"
            ),
            {
                "id": oid,
                "org": org_id,
                "cid": cid,
                "src": src_id,
                "ext": ext_id,
                "cur": currency,
                "amt": amount,
                "ts": occurred_at,
            },
        )
        conn.execute(
            text(
                "INSERT INTO transactions "
                "(id, organization_id, customer_id, order_id, source_system_id, "
                "external_transaction_id, transaction_type, status, currency_code, "
                "amount, occurred_at) "
                "VALUES (:id, :org, :cid, :oid, :src, :ext, 'payment', 'succeeded', "
                ":cur, :amt, :ts)"
            ),
            {
                "id": uuid.uuid4(),
                "org": org_id,
                "cid": cid,
                "oid": oid,
                "src": src_id,
                "ext": f"TX-{ext_id}",
                "cur": currency,
                "amt": amount,
                "ts": occurred_at,
            },
        )


def _fit_test_only_kmeans_pipeline(
    *,
    org_id: uuid.UUID,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    txs: list[TransactionRecord],
    cutoff: datetime,
) -> tuple[Pipeline, dict[str, int]]:
    """Build a TEST-ONLY fitted sklearn KMeans Pipeline in memory (never registered as prod)."""
    window = TemporalWindow.for_observation(cutoff=cutoff, lookback_days=365)
    built = build_segmentation_dataset(
        dataset_id="test_only_kmeans_fit",
        organization_id=str(org_id),
        currency_code="USD",
        window=window,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        min_customers=2,
    )
    x_raw, _ = dataset_to_matrix(built.dataset)
    pre = build_numeric_preprocessor(scale=True)
    x_scaled = pre.fit_transform(x_raw)
    km = KMeans(n_clusters=2, n_init=10, random_state=42)
    km.fit(x_scaled)
    pipe = Pipeline([("preprocess", pre), ("cluster", km)])
    batch = predict_kmeans_segments(pipe, built.dataset, model_id="test-only", model_version="v0")
    clusters = {rec.customer_id: int(rec.prediction_value) for rec in batch.predictions}
    return pipe, clusters


@pytest.mark.integration
def test_membership_history_semantics_retained_departed_noop_rollback_and_static(
    test_db_url: str,
    admin_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Correction A: distinguish snapshot retirement from actual customer membership removal."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_NAME="Customer 360 Corr A",
        APP_ENV="test",
        DATABASE_URL=test_db_url,
        TEST_DATABASE_URL=test_db_url,
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
        JWT_SECRET_KEY="test-only-jwt-secret-key-minimum-32-bytes-0123456789",
        ML_ARTIFACTS_DIR=str(tmp_path / "ml_artifacts"),
        EXPOSE_INVITATION_TOKEN_FOR_DEV=True,
    )
    get_settings.cache_clear()
    app = create_app(settings=settings)
    org_ids: list[uuid.UUID] = []
    now = datetime.now(UTC)
    early = now - timedelta(days=90)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            org_a = _register_org(
                client,
                slug=f"corra-{uuid.uuid4().hex[:6]}",
                email=f"ca_{uuid.uuid4().hex[:6]}@example.com",
                name="CorrA Org",
            )
            org_b = _register_org(
                client,
                slug=f"corrb-{uuid.uuid4().hex[:6]}",
                email=f"cb_{uuid.uuid4().hex[:6]}@example.com",
                name="CorrB Org",
            )
            org_a_id = uuid.UUID(org_a["active_organization"]["id"])
            org_b_id = uuid.UUID(org_b["active_organization"]["id"])
            org_ids.extend([org_a_id, org_b_id])
            hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
            hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

            cust_a = uuid.uuid4()
            cust_b = uuid.uuid4()
            cust_c = uuid.uuid4()
            _insert_customer(
                admin_engine,
                org_id=org_a_id,
                cid=cust_a,
                name="A",
                city="Austin",
                first_seen_at=early,
            )
            _insert_customer(
                admin_engine,
                org_id=org_a_id,
                cid=cust_b,
                name="B",
                city="Austin",
                first_seen_at=early,
            )
            _insert_customer(
                admin_engine,
                org_id=org_a_id,
                cid=cust_c,
                name="C",
                city="Boston",
                first_seen_at=early,
            )

            # Create rule segment matching city == 'Austin' -> {A, B}
            seg_create = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "austin_rule_corr",
                    "segment_type": "rule",
                    "definition": {
                        "version": "1.0",
                        "logic": "and",
                        "conditions": [{"field": "city", "operator": "equals", "value": "Austin"}],
                    },
                },
            )
            assert seg_create.status_code == 201, seg_create.text
            seg_v1_id = seg_create.json()["id"]

            # Snapshot 1 refresh -> {A, B}
            s1_res = client.post(f"/api/v1/segments/{seg_v1_id}/refresh", headers=hdr_a)
            assert s1_res.status_code == 200, s1_res.text
            s1_id = s1_res.json()["segment"]["id"]
            assert s1_res.json()["segment"]["member_count"] == 2

            # Case 2: No membership changes -> Snapshot 2 refresh with identical {A, B}
            s2_noop_res = client.post(f"/api/v1/segments/{s1_id}/refresh", headers=hdr_a)
            assert s2_noop_res.status_code == 200, s2_noop_res.text
            s2_noop_id = s2_noop_res.json()["segment"]["id"]
            assert s2_noop_res.json()["retained_count"] == 2
            assert s2_noop_res.json()["removed_count"] == 0
            assert s2_noop_res.json()["added_count"] == 0

            # Confirm NO customer on retired Snapshot 1 was falsely marked removed_at!
            s1_mems = client.get(
                f"/api/v1/segments/{s1_id}/members?include_historical=true", headers=hdr_a
            )
            assert s1_mems.status_code == 200
            for m in s1_mems.json()["items"]:
                assert m["is_current"] is False
                assert m["removed_at"] is None

            # Case 1: Retained A, departed B, added C -> move B to Boston, C to Austin!
            with admin_engine.begin() as conn:
                conn.execute(
                    text("UPDATE customers SET city = 'Boston' WHERE id = :id"), {"id": cust_b}
                )
                conn.execute(
                    text("UPDATE customers SET city = 'Austin' WHERE id = :id"), {"id": cust_c}
                )

            s3_res = client.post(f"/api/v1/segments/{s2_noop_id}/refresh", headers=hdr_a)
            assert s3_res.status_code == 200, s3_res.text
            s3_id = s3_res.json()["segment"]["id"]
            assert s3_res.json()["added_count"] == 1
            assert s3_res.json()["removed_count"] == 1
            assert s3_res.json()["retained_count"] == 1

            # Verify retired snapshot S2: A has removed_at=None, B has removed_at!=None!
            s2_hist = client.get(
                f"/api/v1/segments/{s2_noop_id}/members?include_historical=true", headers=hdr_a
            )
            assert s2_hist.status_code == 200
            by_cid_s2 = {m["customer_id"]: m for m in s2_hist.json()["items"]}
            assert by_cid_s2[str(cust_a)]["is_current"] is False
            assert by_cid_s2[str(cust_a)]["removed_at"] is None
            assert by_cid_s2[str(cust_b)]["is_current"] is False
            assert by_cid_s2[str(cust_b)]["removed_at"] is not None

            # Verify current snapshot S3: A and C are current with removed_at=None!
            s3_curr = client.get(f"/api/v1/segments/{s3_id}/members", headers=hdr_a)
            assert s3_curr.status_code == 200
            by_cid_s3 = {m["customer_id"]: m for m in s3_curr.json()["items"]}
            assert set(by_cid_s3.keys()) == {str(cust_a), str(cust_c)}
            for row in by_cid_s3.values():
                assert row["is_current"] is True
                assert row["removed_at"] is None

            # Only S3 is current across snapshot history; S2 remains historically queryable.
            snaps = client.get(f"/api/v1/segments/{s3_id}/snapshots", headers=hdr_a).json()
            current_snaps = [s for s in snaps if s["is_current"]]
            assert [s["id"] for s in current_snaps] == [s3_id]
            assert client.get(f"/api/v1/segments/{s2_noop_id}", headers=hdr_a).status_code == 200

            # Case 3: Failed refresh during publication leaves S3 current with zero partial rows.
            def _boom(*args: Any, **kwargs: Any) -> None:
                raise RuntimeError("Simulated audit write failure during snapshot publication")

            monkeypatch.setattr(segment_service, "record_audit_event", _boom)
            fail_resp = client.post(f"/api/v1/segments/{s3_id}/refresh", headers=hdr_a)
            assert fail_resp.status_code == 500
            monkeypatch.undo()

            after_snaps = client.get(f"/api/v1/segments/{s3_id}/snapshots", headers=hdr_a).json()
            assert len(after_snaps) == len(snaps)
            assert [s["id"] for s in after_snaps if s["is_current"]] == [s3_id]
            after_mems = client.get(f"/api/v1/segments/{s3_id}/members", headers=hdr_a).json()
            assert {m["customer_id"] for m in after_mems["items"]} == {str(cust_a), str(cust_c)}

            # Case 4: Static explicit removal preserves history & re-addition gives 1 current row.
            st_resp = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "static_readd_corr",
                    "segment_type": "static",
                    "initial_customer_ids": [str(cust_a)],
                },
            )
            assert st_resp.status_code == 201, st_resp.text
            st_id = st_resp.json()["id"]

            rem = client.delete(
                f"/api/v1/segments/{st_id}/members/{cust_a}?reason=explicit", headers=hdr_a
            )
            assert rem.status_code == 200
            assert rem.json()["member_count"] == 0

            re_add = client.post(
                f"/api/v1/segments/{st_id}/members",
                headers=hdr_a,
                json={"customer_ids": [str(cust_a)], "reason": "re-added"},
            )
            assert re_add.status_code == 200
            assert re_add.json()["member_count"] == 1

            st_hist = client.get(
                f"/api/v1/segments/{st_id}/members?include_historical=true", headers=hdr_a
            ).json()["items"]
            assert len(st_hist) == 2
            removed_rows = [m for m in st_hist if not m["is_current"]]
            current_rows = [m for m in st_hist if m["is_current"]]
            assert len(removed_rows) == 1 and removed_rows[0]["removed_at"] is not None
            assert len(current_rows) == 1 and current_rows[0]["removed_at"] is None

            # Cross-tenant forced RLS verification via API and customer360_app session.
            assert client.get(f"/api/v1/segments/{s3_id}/members", headers=hdr_b).status_code == 404
            app_engine = create_engine(test_db_url, future=True)
            try:
                with app_engine.connect() as conn:
                    conn.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(org_b_id)},
                    )
                    visible = conn.execute(
                        text("SELECT COUNT(*) FROM customer_segment_members WHERE segment_id = :s"),
                        {"s": uuid.UUID(s3_id)},
                    ).scalar_one()
                    assert visible == 0
            finally:
                app_engine.dispose()
    finally:
        _cleanup_orgs(admin_engine, org_ids)
        get_settings.cache_clear()


@pytest.mark.integration
def test_ml_kmeans_refresh_orchestration_with_test_only_provider(
    test_db_url: str,
    admin_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Correction B: verify ML refresh orchestration without fabricating production ML models.

    Validates real fitted sklearn KMeans -> dataset builder -> canonical customer mapping ->
    membership persistence -> snapshot retirement/removal semantics -> rollback, while proving
    live production eligibility checks stay strictly enforced on `resolve_and_load_production_model`
    and HTTP routes.
    """
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_NAME="Customer 360 Corr B",
        APP_ENV="test",
        DATABASE_URL=test_db_url,
        TEST_DATABASE_URL=test_db_url,
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
        JWT_SECRET_KEY="test-only-jwt-secret-key-minimum-32-bytes-0123456789",
        ML_ARTIFACTS_DIR=str(tmp_path / "ml_artifacts"),
        EXPOSE_INVITATION_TOKEN_FOR_DEV=True,
    )
    get_settings.cache_clear()
    app = create_app(settings=settings)
    org_ids: list[uuid.UUID] = []
    now = datetime.now(UTC)
    early = now - timedelta(days=120)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            org_a = _register_org(
                client,
                slug=f"mlorch-{uuid.uuid4().hex[:6]}",
                email=f"mlo_{uuid.uuid4().hex[:6]}@example.com",
                name="ML Orch Test",
            )
            org_a_id = uuid.UUID(org_a["active_organization"]["id"])
            user_id = uuid.UUID(org_a["user"]["id"])
            org_ids.append(org_a_id)
            hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}

            src_id = uuid.uuid4()
            with admin_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO source_systems "
                        "(id, organization_id, system_key, name, system_type) "
                        "VALUES (:id, :org, 'shop_ml', 'Shop ML', 'ecommerce')"
                    ),
                    {"id": src_id, "org": org_a_id},
                )

            # High spenders (with merged stub rolling into c_hi1) vs low spenders.
            c_hi1, c_hi2, c_lo1, c_lo2, c_stub = (uuid.uuid4() for _ in range(5))
            for cid, name, status, merged_into in [
                (c_hi1, "High 1", "active", None),
                (c_hi2, "High 2", "active", None),
                (c_lo1, "Low 1", "active", None),
                (c_lo2, "Low 2", "active", None),
                (c_stub, "High 1 Dup", "merged", c_hi1),
            ]:
                _insert_customer(
                    admin_engine,
                    org_id=org_a_id,
                    cid=cid,
                    name=name,
                    city="Austin",
                    status=status,
                    merged_into=merged_into,
                    first_seen_at=early,
                )

            for cid, ext, amt, days_ago in [
                (c_hi1, "O1", Decimal("900.00"), 3),
                (c_stub, "O2", Decimal("200.00"), 4),  # rolls up into canonical c_hi1!
                (c_hi2, "O3", Decimal("1000.00"), 5),
                (c_lo1, "O4", Decimal("15.00"), 90),
                (c_lo2, "O5", Decimal("20.00"), 95),
            ]:
                _insert_order_and_payment(
                    admin_engine,
                    org_id=org_a_id,
                    src_id=src_id,
                    cid=cid,
                    ext_id=ext,
                    amount=amt,
                    occurred_at=now - timedelta(days=days_ago),
                )

            # TEST-ONLY synthetic_test models (NEVER dataset_provenance='production' or active!).
            m1_id, m2_id, m3_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            with admin_engine.begin() as conn:
                for mid, ver in [
                    (m1_id, "v0-test-only-1"),
                    (m2_id, "v0-test-only-2"),
                    (m3_id, "v0-test-only-3"),
                ]:
                    conn.execute(
                        text(
                            "INSERT INTO ml_models "
                            "(id, organization_id, model_type, model_name, version, algorithm, "
                            "status, is_active, dataset_provenance, dataset_reference, "
                            "feature_schema_version, feature_definitions_version, currency_code, "
                            "trained_at) "
                            "VALUES (:id, :org, 'kmeans_segmentation', "
                            "'TEST_ONLY_ORCHESTRATION_KMEANS', :ver, 'KMeans', 'trained', false, "
                            "'synthetic_test', 'test_only_ds', 'v1.0.0', 'v1.0.0', 'USD', :ts)"
                        ),
                        {"id": mid, "org": org_a_id, "ver": ver, "ts": now},
                    )
                # Initial neutral cluster_0 segment row tied strictly to synthetic_test m1.
                seg1_id = uuid.uuid4()
                conn.execute(
                    text(
                        "INSERT INTO customer_segments "
                        "(id, organization_id, model_id, segment_type, segment_key, display_name, "
                        "definition_json, currency_code, snapshot_version, is_current, "
                        "lifecycle_status, member_count) "
                        "VALUES (:id, :org, :mid, 'ml_kmeans', 'cluster_0', 'cluster_0', "
                        "CAST(:defn AS jsonb), 'USD', 1, true, 'active', 0)"
                    ),
                    {
                        "id": seg1_id,
                        "org": org_a_id,
                        "mid": m1_id,
                        "defn": '{"version":"1.0","cluster_id":0}',
                    },
                )

            # Build real fitted sklearn Pipeline strictly in memory from test DB fixture rows.
            cust_recs = [
                CustomerRecord(
                    customer_id=str(c),
                    organization_id=str(org_a_id),
                    lifecycle_status="merged" if c == c_stub else "active",
                    first_seen_at=early,
                    merged_into_customer_id=str(c_hi1) if c == c_stub else None,
                )
                for c in (c_hi1, c_hi2, c_lo1, c_lo2, c_stub)
            ]
            ord_recs = [
                OrderRecord(
                    order_id=f"o-{i}",
                    organization_id=str(org_a_id),
                    customer_id=str(cid),
                    source_system_id=str(src_id),
                    external_order_id=ext,
                    order_status="paid",
                    currency_code="USD",
                    total_amount=amt,
                    ordered_at=now - timedelta(days=days_ago),
                )
                for i, (cid, ext, amt, days_ago) in enumerate(
                    [
                        (c_hi1, "O1", Decimal("900.00"), 3),
                        (c_stub, "O2", Decimal("200.00"), 4),
                        (c_hi2, "O3", Decimal("1000.00"), 5),
                        (c_lo1, "O4", Decimal("15.00"), 90),
                        (c_lo2, "O5", Decimal("20.00"), 95),
                    ]
                )
            ]
            tx_recs = [
                TransactionRecord(
                    transaction_id=f"t-{i}",
                    organization_id=str(org_a_id),
                    customer_id=str(cid),
                    source_system_id=str(src_id),
                    external_transaction_id=f"TX-{ext}",
                    transaction_type="payment",
                    status="succeeded",
                    currency_code="USD",
                    amount=amt,
                    occurred_at=now - timedelta(days=days_ago),
                    order_id=f"o-{i}",
                )
                for i, (cid, ext, amt, days_ago) in enumerate(
                    [
                        (c_hi1, "O1", Decimal("900.00"), 3),
                        (c_stub, "O2", Decimal("200.00"), 4),
                        (c_hi2, "O3", Decimal("1000.00"), 5),
                        (c_lo1, "O4", Decimal("15.00"), 90),
                        (c_lo2, "O5", Decimal("20.00"), 95),
                    ]
                )
            ]
            pipe, cluster_map = _fit_test_only_kmeans_pipeline(
                org_id=org_a_id, customers=cust_recs, orders=ord_recs, txs=tx_recs, cutoff=now
            )
            target_c0_expected = {uuid.UUID(k) for k, v in cluster_map.items() if v == 0}
            assert len(target_c0_expected) == 2
            assert c_stub not in target_c0_expected  # merged stub NEVER emitted as member!

            with admin_engine.begin() as conn:
                membership_id = conn.execute(
                    text(
                        "SELECT id FROM organization_memberships "
                        "WHERE user_id = :u AND organization_id = :o"
                    ),
                    {"u": user_id, "o": org_a_id},
                ).scalar_one()

            app_engine = create_engine(test_db_url, future=True)
            session_factory = sessionmaker(bind=app_engine, expire_on_commit=False)
            principal = TenantPrincipal(
                user_id=user_id,
                organization_id=org_a_id,
                membership_id=membership_id,
                roles=frozenset({RoleName.OWNER.value}),
                permissions=permissions_for_role(RoleName.OWNER.value),
            )
            try:
                # 1. Independently confirm production resolver STILL rejects synthetic_test m2!
                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    prod_check = resolve_and_load_production_model(
                        s,
                        organization_id=org_a_id,
                        model_type="kmeans_segmentation",
                        storage_root=tmp_path / "ml_artifacts",
                        cache_max_items=2,
                        requested_model_id=m2_id,
                    )
                    assert isinstance(prod_check, ModelLoadFailure)

                # 2. HTTP route rejects missing active prod model (503) & extra _model_resolver.
                assert (
                    client.post(f"/api/v1/segments/{seg1_id}/refresh", headers=hdr_a).status_code
                    == 503
                )
                bad_extra = client.post(
                    f"/api/v1/segments/{seg1_id}/refresh",
                    headers=hdr_a,
                    json={"_model_resolver": "forbidden"},
                )
                assert bad_extra.status_code == 422

                # 3. Successful ML refresh orchestration via isolated TEST-ONLY provider -> v2!
                def _test_only_provider(
                    sess: Session, *, requested_model_id: uuid.UUID | None, **_: Any
                ) -> LoadedProductionModel:
                    assert requested_model_id is not None
                    mdl = sess.get(MLModel, requested_model_id)
                    assert mdl is not None
                    assert mdl.dataset_provenance == "synthetic_test"
                    return LoadedProductionModel(model=mdl, pipeline=pipe, cache_hit=False)

                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    res_v2 = refresh_segment(
                        s,
                        principal=principal,
                        segment_id=seg1_id,
                        payload=SegmentRefreshRequest(observation_cutoff=now, model_id=m2_id),
                        settings=settings,
                        _model_resolver=_test_only_provider,
                    )
                assert res_v2.status == "refreshed"
                assert res_v2.segment.snapshot_version == 2
                assert res_v2.segment.model_id == m2_id
                assert res_v2.segment.segment_key == "cluster_0"  # neutral label preserved!
                assert res_v2.segment.member_count == 2

                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    v2_mems = (
                        s.query(CustomerSegmentMember)
                        .filter(
                            CustomerSegmentMember.organization_id == org_a_id,
                            CustomerSegmentMember.segment_id == res_v2.segment.id,
                        )
                        .all()
                    )
                    assert {m.customer_id for m in v2_mems} == target_c0_expected
                    assert all(m.is_current and m.removed_at is None for m in v2_mems)
                    assert all(
                        m.assignment_metadata_json["cluster_label"] == "cluster_0" for m in v2_mems
                    )

                # 4. Duplicate model snapshot (same m2) rejected with 409.
                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    with pytest.raises(ConflictError) as exc_info:
                        refresh_segment(
                            s,
                            principal=principal,
                            segment_id=res_v2.segment.id,
                            payload=SegmentRefreshRequest(observation_cutoff=now, model_id=m2_id),
                            settings=settings,
                            _model_resolver=_test_only_provider,
                        )
                    assert exc_info.value.code == "SEGMENT_SNAPSHOT_EXISTS"

                # 5. Failure rollback during publication leaves v2 current and intact.
                def _boom(*args: Any, **kwargs: Any) -> None:
                    raise RuntimeError("Simulated ML snapshot publish failure")

                monkeypatch.setattr(segment_service, "record_audit_event", _boom)
                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    with pytest.raises(RuntimeError, match="Simulated ML snapshot"):
                        refresh_segment(
                            s,
                            principal=principal,
                            segment_id=res_v2.segment.id,
                            payload=SegmentRefreshRequest(observation_cutoff=now, model_id=m3_id),
                            settings=settings,
                            _model_resolver=_test_only_provider,
                        )
                monkeypatch.undo()

                with session_factory() as s:
                    set_security_context(s, user_id=user_id, org_id=org_a_id)
                    v2_row = s.get(CustomerSegment, res_v2.segment.id)
                    assert v2_row is not None and v2_row.is_current is True
                    m3_rows = (
                        s.query(CustomerSegment)
                        .filter(
                            CustomerSegment.organization_id == org_a_id,
                            CustomerSegment.model_id == m3_id,
                        )
                        .count()
                    )
                    assert m3_rows == 0
            finally:
                app_engine.dispose()
    finally:
        _cleanup_orgs(admin_engine, org_ids)
        get_settings.cache_clear()
