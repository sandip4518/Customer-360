"""Integration tests for Phase 8 Stage 2 segmentation lifecycle, RLS, RBAC & all 4 types."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import joblib
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import Settings, get_settings
from app.main import create_app


def _register_org(
    client: TestClient,
    *,
    email: str,
    slug: str,
    name: str,
    currency: str = "USD",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"Owner {name}",
            "password": "StrongPassword!1234",
            "organization_name": name,
            "organization_slug": slug,
            "default_currency": currency,
            "timezone": "UTC",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _invite_and_accept_role(
    client: TestClient,
    *,
    admin_token: str,
    org_id: str,
    org_slug: str,
    email: str,
    role_name: str,
) -> str:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": email, "role": role_name},
    )
    assert inv.status_code == 201, inv.text
    acc = client.post(
        "/api/v1/invitations/accept",
        json={
            "token": inv.json()["invitation_token"],
            "full_name": f"{role_name} User",
            "password": "StrongPassword!1234",
        },
    )
    assert acc.status_code == 200, acc.text
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "StrongPassword!1234",
            "organization_slug": org_slug,
        },
    )
    assert login.status_code == 200, login.text
    return str(login.json()["access_token"])


def _seed_commerce_fixture(
    admin_engine: Engine,
    *,
    org_id: uuid.UUID,
    now: datetime,
) -> dict[str, uuid.UUID]:
    """Insert isolated synthetic source/customers/orders/transactions inside test DB."""
    src_id = uuid.uuid4()
    c1 = uuid.uuid4()  # high USD spender, US
    c2 = uuid.uuid4()  # low USD spender, IN
    c3 = uuid.uuid4()  # INR only spender
    c4 = uuid.uuid4()  # merged stub -> c1
    c5 = uuid.uuid4()  # zero orders, active

    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, system_type) "
                "VALUES (:id, :org, 'shop_test', 'Shop Test', 'ecommerce')"
            ),
            {"id": src_id, "org": org_id},
        )
        for cid, name, country, city, status, merged_into in [
            (c1, "Alice Alpha", "US", "Austin", "active", None),
            (c2, "Bob Beta", "IN", "Mumbai", "active", None),
            (c3, "Chitra Gamma", "IN", "Pune", "active", None),
            (c4, "Alice Dup", "US", "Austin", "merged", c1),
            (c5, "Dave Zero", "US", "Seattle", "active", None),
        ]:
            conn.execute(
                text(
                    "INSERT INTO customers "
                    "(id, organization_id, full_name, primary_email, country_code, city, "
                    "lifecycle_status, merged_into_customer_id, first_seen_at, last_activity_at) "
                    "VALUES (:id, :org, :name, :email, :cc, :city, :st, :mi, :fs, :la)"
                ),
                {
                    "id": cid,
                    "org": org_id,
                    "name": name,
                    "email": f"{cid.hex[:8]}@example.com",
                    "cc": country,
                    "city": city,
                    "st": status,
                    "mi": merged_into,
                    "fs": now - timedelta(days=120),
                    "la": now - timedelta(days=5) if cid != c5 else now - timedelta(days=100),
                },
            )

        orders = [
            # c1 has 2 USD orders (300 + 200 = 500) + 1 USD order via merged stub c4 (100)
            (uuid.uuid4(), c1, "ORD-1", "paid", "USD", Decimal("300.00"), now - timedelta(days=5)),
            (uuid.uuid4(), c1, "ORD-2", "paid", "USD", Decimal("200.00"), now - timedelta(days=20)),
            (uuid.uuid4(), c4, "ORD-3", "paid", "USD", Decimal("100.00"), now - timedelta(days=30)),
            # c2 has 1 USD order (50)
            (uuid.uuid4(), c2, "ORD-4", "paid", "USD", Decimal("50.00"), now - timedelta(days=60)),
            # c3 has 1 INR order (10000) — must NOT bleed into USD monetary segments!
            (
                uuid.uuid4(),
                c3,
                "ORD-5",
                "paid",
                "INR",
                Decimal("10000.00"),
                now - timedelta(days=10),
            ),
        ]
        for oid, cid, ext_id, st, cur, amt, ts in orders:
            conn.execute(
                text(
                    "INSERT INTO orders "
                    "(id, organization_id, customer_id, source_system_id, external_order_id, "
                    "order_status, currency_code, total_amount, ordered_at) "
                    "VALUES (:id, :org, :cid, :src, :ext, :st, :cur, :amt, :ts)"
                ),
                {
                    "id": oid,
                    "org": org_id,
                    "cid": cid,
                    "src": src_id,
                    "ext": ext_id,
                    "st": st,
                    "cur": cur,
                    "amt": amt,
                    "ts": ts,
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
                    "cur": cur,
                    "amt": amt,
                    "ts": ts,
                },
            )
    return {"c1": c1, "c2": c2, "c3": c3, "c4": c4, "c5": c5, "src_id": src_id}


def _cleanup_org(admin_engine: Engine, org_ids: list[uuid.UUID]) -> None:
    if not org_ids:
        return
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
                conn.execute(
                    text(f"DELETE FROM {tbl} WHERE organization_id = :org"),
                    {"org": oid},
                )
            conn.execute(text("DELETE FROM organizations WHERE id = :org"), {"org": oid})


@pytest.mark.integration
def test_segments_lifecycle_all_types_rls_and_rbac(
    test_db_url: str,
    admin_engine: Engine,
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_NAME="Customer 360 Segment Test",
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

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            org_a = _register_org(
                client,
                email=f"own_a_{uuid.uuid4().hex[:6]}@example.com",
                slug=f"seg-a-{uuid.uuid4().hex[:6]}",
                name="Org Alpha",
            )
            org_b = _register_org(
                client,
                email=f"own_b_{uuid.uuid4().hex[:6]}@example.com",
                slug=f"seg-b-{uuid.uuid4().hex[:6]}",
                name="Org Beta",
            )
            org_a_id = uuid.UUID(org_a["active_organization"]["id"])
            org_a_slug = str(org_a["active_organization"]["slug"])
            org_b_id = uuid.UUID(org_b["active_organization"]["id"])
            org_ids.extend([org_a_id, org_b_id])
            tok_a = str(org_a["access_token"])
            tok_b = str(org_b["access_token"])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            ids_a = _seed_commerce_fixture(admin_engine, org_id=org_a_id, now=now)
            ids_b = _seed_commerce_fixture(admin_engine, org_id=org_b_id, now=now)

            # ---- 1. Truthful empty state initially ----
            empty_res = client.get("/api/v1/segments", headers=hdr_a)
            assert empty_res.status_code == 200
            assert empty_res.json()["items"] == []
            assert empty_res.json()["total"] == 0

            # ---- 2. RULE segment: currency isolation & canonical merge rollup ----
            rule_resp = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "usd_high_spend",
                    "segment_type": "rule",
                    "display_name": "USD Spend >= 400",
                    "currency_code": "USD",
                    "definition": {
                        "version": "1.0",
                        "currency_code": "USD",
                        "logic": "and",
                        "conditions": [
                            {
                                "field": "net_spend",
                                "operator": "greater_than_or_equal",
                                "value": "400",
                            },
                            {"field": "lifecycle_status", "operator": "equals", "value": "active"},
                        ],
                    },
                },
            )
            assert rule_resp.status_code == 201, rule_resp.text
            rule_id = rule_resp.json()["id"]

            ref_rule = client.post(f"/api/v1/segments/{rule_id}/refresh", headers=hdr_a)
            assert ref_rule.status_code == 200, ref_rule.text
            ref_data = ref_rule.json()
            assert ref_data["status"] == "refreshed"
            assert ref_data["segment"]["snapshot_version"] == 2
            assert ref_data["segment"]["member_count"] == 1  # only c1 (c3 is INR, c4 merged->c1)
            rule_v2_id = ref_data["segment"]["id"]

            # Member check: only c1
            mems = client.get(f"/api/v1/segments/{rule_v2_id}/members", headers=hdr_a)
            assert mems.status_code == 200
            assert [m["customer_id"] for m in mems.json()["items"]] == [str(ids_a["c1"])]

            # Currency-separated stats (c1 has 3 USD orders incl merged stub c4 = 600.00!)
            stats = client.get(f"/api/v1/segments/{rule_v2_id}/statistics", headers=hdr_a)
            assert stats.status_code == 200, stats.text
            assert stats.json()["current_member_count"] == 1
            assert stats.json()["currency_stats"] == [
                {
                    "currency_code": "USD",
                    "purchasing_customers": 1,
                    "eligible_order_count": 3,
                    "net_revenue": "600.00",
                    "aov": "200.00",
                    "avg_historical_clv": "600.00",
                }
            ]

            # Snapshot history preserved (v2 current, v1 historical)
            snaps = client.get(f"/api/v1/segments/{rule_v2_id}/snapshots", headers=hdr_a)
            assert snaps.status_code == 200
            assert [(s["snapshot_version"], s["is_current"]) for s in snaps.json()] == [
                (2, True),
                (1, False),
            ]

            # ---- 3. RFM segment: reuses Phase 6 single-currency scoring ----
            rfm_resp = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "rfm_recent_usd",
                    "segment_type": "rfm",
                    "currency_code": "USD",
                    "definition": {
                        "version": "1.0",
                        "currency_code": "USD",
                        "recency_max": 30,
                        "frequency_min": 2,
                    },
                },
            )
            assert rfm_resp.status_code == 201, rfm_resp.text
            rfm_ref = client.post(
                f"/api/v1/segments/{rfm_resp.json()['id']}/refresh",
                headers=hdr_a,
            )
            assert rfm_ref.status_code == 200, rfm_ref.text
            assert rfm_ref.json()["segment"]["member_count"] == 1

            # ---- 4. STATIC segment: canonical resolution, cross-tenant block, history ----
            stat_resp = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "manual_cohort",
                    "segment_type": "static",
                    "display_name": "Manual List",
                    "initial_customer_ids": [str(ids_a["c4"])],  # merged stub resolves to c1!
                },
            )
            assert stat_resp.status_code == 201, stat_resp.text
            stat_id = stat_resp.json()["id"]
            assert stat_resp.json()["member_count"] == 1

            # Adding c1 again skips duplicate
            dup_add = client.post(
                f"/api/v1/segments/{stat_id}/members",
                headers=hdr_a,
                json={"customer_ids": [str(ids_a["c1"])]},
            )
            assert dup_add.status_code == 200
            assert dup_add.json()["added_count"] == 0
            assert dup_add.json()["skipped_duplicates"] == 1

            # Cross-tenant static customer injection MUST fail (404)
            xt_add = client.post(
                f"/api/v1/segments/{stat_id}/members",
                headers=hdr_a,
                json={"customer_ids": [str(ids_b["c1"])]},
            )
            assert xt_add.status_code == 404

            # Soft-remove c1 preserves historical row, then re-adding inserts a fresh current row
            rem = client.delete(
                f"/api/v1/segments/{stat_id}/members/{ids_a['c1']}?reason=cleanup",
                headers=hdr_a,
            )
            assert rem.status_code == 200
            assert rem.json()["member_count"] == 0

            re_add = client.post(
                f"/api/v1/segments/{stat_id}/members",
                headers=hdr_a,
                json={"customer_ids": [str(ids_a["c1"])]},
            )
            assert re_add.status_code == 200
            assert re_add.json()["added_count"] == 1

            hist_mems = client.get(
                f"/api/v1/segments/{stat_id}/members?include_historical=true",
                headers=hdr_a,
            )
            assert hist_mems.status_code == 200
            assert hist_mems.json()["total"] == 2
            states = sorted(m["is_current"] for m in hist_mems.json()["items"])
            assert states == [False, True]

            # ---- 5. ML K-Means: synthetic model FORBIDDEN; missing prod model -> 503 ----
            syn_model_id = uuid.uuid4()
            prod_model_id = uuid.uuid4()
            with admin_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO ml_models "
                        "(id, organization_id, model_type, model_name, version, algorithm, "
                        "status, is_active, dataset_provenance, dataset_reference, "
                        "feature_schema_version, feature_definitions_version, currency_code, "
                        "trained_at) "
                        "VALUES (:id, :org, 'kmeans_segmentation', 'KM Syn', 'v0-syn', 'KMeans', "
                        "'trained', false, 'synthetic_test', 'syn_ds', 'v1.0.0', 'v1.0.0', 'USD', "
                        ":ts)"
                    ),
                    {"id": syn_model_id, "org": org_a_id, "ts": now},
                )
            bad_ml = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "cluster_0",
                    "segment_type": "ml_kmeans",
                    "model_id": str(syn_model_id),
                    "cluster_id": 0,
                },
            )
            assert bad_ml.status_code == 409
            assert bad_ml.json()["error"]["code"] == "SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN"

            # Create a dummy trained production artifact for compatibility + failed refresh test
            art_rel = f"{org_a_id}/kmeans_segmentation/{prod_model_id}.joblib"
            art_path = tmp_path / "ml_artifacts" / art_rel
            art_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump({"placeholder": True}, art_path)
            raw_bytes = art_path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            with admin_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO ml_models "
                        "(id, organization_id, model_type, model_name, version, algorithm, "
                        "status, is_active, dataset_provenance, dataset_reference, "
                        "feature_schema_version, feature_definitions_version, currency_code, "
                        "artifact_key, artifact_checksum_sha256, artifact_size_bytes, serializer, "
                        "trained_at) "
                        "VALUES (:id, :org, 'kmeans_segmentation', 'KM Prod', 'v1.0.0', 'KMeans', "
                        "'trained', false, 'production', 'prod_ds', 'v1.0.0', 'v1.0.0', 'USD', "
                        ":key, :sha, :sz, 'joblib', :ts)"
                    ),
                    {
                        "id": prod_model_id,
                        "org": org_a_id,
                        "key": art_rel,
                        "sha": sha,
                        "sz": len(raw_bytes),
                        "ts": now,
                    },
                )
            ok_ml = client.post(
                "/api/v1/segments",
                headers=hdr_a,
                json={
                    "segment_key": "cluster_0",
                    "segment_type": "ml_kmeans",
                    "model_id": str(prod_model_id),
                    "cluster_id": 0,
                },
            )
            assert ok_ml.status_code == 201, ok_ml.text
            ml_seg_id = ok_ml.json()["id"]

            # Refresh with NO active production model fails cleanly with 503 & keeps prior v1 intact
            ml_ref_fail = client.post(f"/api/v1/segments/{ml_seg_id}/refresh", headers=hdr_a)
            assert ml_ref_fail.status_code == 503
            assert ml_ref_fail.json()["error"]["code"] == "MODEL_UNAVAILABLE"
            ml_still_here = client.get(f"/api/v1/segments/{ml_seg_id}", headers=hdr_a)
            assert ml_still_here.status_code == 200
            assert ml_still_here.json()["is_current"] is True
            assert ml_still_here.json()["snapshot_version"] == 1

            # Existing Phase 7 /api/v1/ml/segments endpoint remains intact
            legacy_ml_list = client.get("/api/v1/ml/segments", headers=hdr_a)
            assert legacy_ml_list.status_code == 200
            assert legacy_ml_list.json()["total"] == 1

            # ---- 6. Cross-tenant isolation at API layer ----
            assert client.get(f"/api/v1/segments/{rule_v2_id}", headers=hdr_b).status_code == 404
            assert (
                client.get(f"/api/v1/segments/{rule_v2_id}/members", headers=hdr_b).status_code
                == 404
            )
            assert (
                client.post(f"/api/v1/segments/{rule_v2_id}/refresh", headers=hdr_b).status_code
                == 404
            )

            # ---- 7. Five-role RBAC enforcement ----
            tok_an = _invite_and_accept_role(
                client,
                admin_token=tok_a,
                org_id=str(org_a_id),
                org_slug=org_a_slug,
                email=f"an_{uuid.uuid4().hex[:6]}@example.com",
                role_name="ANALYST",
            )
            tok_sup = _invite_and_accept_role(
                client,
                admin_token=tok_a,
                org_id=str(org_a_id),
                org_slug=org_a_slug,
                email=f"sup_{uuid.uuid4().hex[:6]}@example.com",
                role_name="SUPPORT_AGENT",
            )
            tok_vw = _invite_and_accept_role(
                client,
                admin_token=tok_a,
                org_id=str(org_a_id),
                org_slug=org_a_slug,
                email=f"vw_{uuid.uuid4().hex[:6]}@example.com",
                role_name="VIEWER",
            )
            hdr_an = {"Authorization": f"Bearer {tok_an}"}
            hdr_sup = {"Authorization": f"Bearer {tok_sup}"}
            hdr_vw = {"Authorization": f"Bearer {tok_vw}"}

            # ANALYST: read/refresh/update allowed; archive & static member edits blocked.
            assert client.get("/api/v1/segments", headers=hdr_an).status_code == 200
            assert (
                client.post(f"/api/v1/segments/{rule_v2_id}/refresh", headers=hdr_an).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/v1/segments/{rule_v2_id}",
                    headers=hdr_an,
                    json={"lifecycle_status": "archived"},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/v1/segments/{stat_id}/members",
                    headers=hdr_an,
                    json={"customer_ids": [str(ids_a["c2"])]},
                ).status_code
                == 403
            )

            # SUPPORT_AGENT has zero segment access by default
            assert client.get("/api/v1/segments", headers=hdr_sup).status_code == 403
            assert (
                client.post(
                    "/api/v1/segments",
                    headers=hdr_sup,
                    json={"segment_key": "sup_test", "segment_type": "static"},
                ).status_code
                == 403
            )

            # VIEWER is strictly read-only
            assert client.get("/api/v1/segments", headers=hdr_vw).status_code == 200
            assert (
                client.get(f"/api/v1/segments/{rule_v2_id}/members", headers=hdr_vw).status_code
                == 200
            )
            assert (
                client.post(
                    "/api/v1/segments",
                    headers=hdr_vw,
                    json={"segment_key": "vw_test", "segment_type": "static"},
                ).status_code
                == 403
            )
            assert (
                client.post(f"/api/v1/segments/{rule_v2_id}/refresh", headers=hdr_vw).status_code
                == 403
            )

            # ---- 8. Direct DB RLS & least-privilege grants via customer360_app ----
            from sqlalchemy import create_engine

            app_engine = create_engine(test_db_url, future=True)
            try:
                with app_engine.connect() as conn:
                    conn.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(org_b_id)},
                    )
                    # Org B sees zero Org A segments under forced RLS.
                    seen = conn.execute(
                        text("SELECT COUNT(*) FROM customer_segments WHERE id = :sid"),
                        {"sid": uuid.UUID(rule_v2_id)},
                    ).scalar_one()
                    assert seen == 0

                    # No DELETE grant on customer_segments or customer_segment_members.
                    with pytest.raises(DBAPIError):
                        conn.execute(text("DELETE FROM customer_segments"))
                with app_engine.connect() as conn, pytest.raises(DBAPIError):
                    conn.execute(text("DELETE FROM customer_segment_members"))
            finally:
                app_engine.dispose()

            # ---- 9. DB CHECK & NULL-safe partial unique index enforcement ----
            with admin_engine.connect() as conn:
                with pytest.raises(IntegrityError):
                    conn.execute(
                        text(
                            "INSERT INTO customer_segments "
                            "(organization_id, segment_type, segment_key, model_id) "
                            "VALUES (:org, 'rule', 'bad_null_chk', :mid)"
                        ),
                        {"org": org_a_id, "mid": prod_model_id},
                    )
                    conn.commit()
                conn.rollback()
            with admin_engine.connect() as conn:
                with pytest.raises(IntegrityError):
                    conn.execute(
                        text(
                            "INSERT INTO customer_segments "
                            "(organization_id, segment_type, segment_key, "
                            "is_current, snapshot_version) "
                            "VALUES (:org, 'rule', 'usd_high_spend', true, 99)"
                        ),
                        {"org": org_a_id},
                    )
                    conn.commit()
                conn.rollback()
    finally:
        _cleanup_org(admin_engine, org_ids)
        get_settings.cache_clear()
