"""Stage 5 tenant isolation, 5-role RBAC matrix, audit-log pagination, and DB attack tests."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.permissions import RoleName


def _register(client: TestClient, *, email: str, slug: str, name: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"{name} Owner",
            "password": "SecurePass123",
            "organization_name": name,
            "organization_slug": slug,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _invite_and_login(
    client: TestClient,
    *,
    org_id: str,
    owner_headers: dict[str, str],
    email: str,
    role: RoleName,
) -> dict[str, Any]:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        json={"email": email, "role": role.value},
        headers=owner_headers,
    )
    assert inv.status_code == 201, inv.text
    tok = inv.json()["invitation_token"]
    acc = client.post(
        "/api/v1/invitations/accept",
        json={"token": tok, "full_name": f"{role.value} Member", "password": "SecurePass123"},
    )
    assert acc.status_code == 200, acc.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "SecurePass123"})
    assert login.status_code == 200, login.text
    return login.json()  # type: ignore[no-any-return]


@pytest.mark.integration
def test_cross_tenant_rbac_matrix_and_12_attack_scenarios(
    live_api_client: TestClient,
    db_engine: Engine,
    admin_engine: Engine,
) -> None:
    """Exercise all 5 roles, major domains, cross-tenant attacks, and direct PG RLS/grants."""
    org_a = _register(live_api_client, email="oa@sec5.com", slug="sec5-org-a", name="Org A")
    org_b = _register(live_api_client, email="ob@sec5.com", slug="sec5-org-b", name="Org B")
    org_a_id = org_a["active_organization"]["id"]
    org_b_id = org_b["active_organization"]["id"]
    ha_owner = _headers(org_a["access_token"])
    hb_owner = _headers(org_b["access_token"])

    # Provision ADMIN, ANALYST, SUPPORT_AGENT, VIEWER in Org A.
    tokens: dict[str, dict[str, str]] = {"OWNER": ha_owner}
    for role in (RoleName.ADMIN, RoleName.ANALYST, RoleName.SUPPORT_AGENT, RoleName.VIEWER):
        data = _invite_and_login(
            live_api_client,
            org_id=org_a_id,
            owner_headers=ha_owner,
            email=f"{role.value.lower()}@sec5.com",
            role=role,
        )
        tokens[role.value] = _headers(data["access_token"])

    # Seed Org A objects across domains.
    src_a = live_api_client.post(
        "/api/v1/source-systems",
        json={"name": "A CRM", "system_key": "a_crm", "system_type": "crm"},
        headers=ha_owner,
    )
    assert src_a.status_code == 201, src_a.text
    cust_a = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Alice Tenant A", "primary_email": "alice.a@sec5.com"},
        headers=ha_owner,
    )
    assert cust_a.status_code == 201, cust_a.text
    cust_a_id = cust_a.json()["id"]

    # Internal note (restricted to OWNER/ADMIN).
    note_a = live_api_client.post(
        "/api/v1/interactions",
        json={
            "customer_id": cust_a_id,
            "interaction_type": "note",
            "visibility": "internal_note",
            "subject": "Confidential retention risk",
            "description": "Executive escalation context",
            "occurred_at": "2026-12-01T10:00:00Z",
        },
        headers=ha_owner,
    )
    assert note_a.status_code == 201, note_a.text
    note_a_id = note_a.json()["id"]

    # Support ticket in Org A.
    tkt_a = live_api_client.post(
        "/api/v1/support-tickets",
        json={
            "customer_id": cust_a_id,
            "subject": "Billing query",
            "category": "billing",
            "priority": "medium",
        },
        headers=ha_owner,
    )
    assert tkt_a.status_code == 201, tkt_a.text
    tkt_a_id = tkt_a.json()["id"]

    # Segment in Org A (static).
    seg_a = live_api_client.post(
        "/api/v1/segments",
        json={
            "segment_type": "static",
            "segment_key": "vip_a",
            "display_name": "VIP A",
            "description": "Tenant A VIP segment",
        },
        headers=ha_owner,
    )
    assert seg_a.status_code == 201, seg_a.text
    seg_a_id = seg_a.json()["id"]

    # Campaign in Org A.
    camp_a = live_api_client.post(
        "/api/v1/campaigns",
        json={
            "name": "Tenant A Campaign",
            "campaign_type": "email",
            "objective": "retention",
        },
        headers=ha_owner,
    )
    assert camp_a.status_code == 201, camp_a.text
    camp_a_id = camp_a.json()["id"]

    # 1. Cross-tenant reads & guessed UUID IDORs -> 404 / 403.
    assert (
        live_api_client.get(f"/api/v1/customers/{cust_a_id}", headers=hb_owner).status_code == 404
    )
    assert (
        live_api_client.get(f"/api/v1/customers/{uuid.uuid4()}", headers=hb_owner).status_code
        == 404
    )
    assert (
        live_api_client.get(f"/api/v1/interactions/{note_a_id}", headers=hb_owner).status_code
        == 404
    )
    assert (
        live_api_client.get(f"/api/v1/support-tickets/{tkt_a_id}", headers=hb_owner).status_code
        == 404
    )
    assert live_api_client.get(f"/api/v1/segments/{seg_a_id}", headers=hb_owner).status_code == 404
    assert (
        live_api_client.get(f"/api/v1/campaigns/{camp_a_id}", headers=hb_owner).status_code == 404
    )
    assert (
        live_api_client.get(
            f"/api/v1/organizations/{org_a_id}/audit-logs", headers=hb_owner
        ).status_code
        == 403
    )

    # 2. Cross-tenant updates -> 404.
    assert (
        live_api_client.patch(
            f"/api/v1/customers/{cust_a_id}",
            json={"full_name": "Hacked"},
            headers=hb_owner,
        ).status_code
        == 404
    )
    assert (
        live_api_client.patch(
            f"/api/v1/support-tickets/{tkt_a_id}",
            json={"priority": "urgent"},
            headers=hb_owner,
        ).status_code
        == 404
    )
    assert (
        live_api_client.patch(
            f"/api/v1/campaigns/{camp_a_id}",
            json={"name": "Hijacked"},
            headers=hb_owner,
        ).status_code
        == 404
    )

    # 3. Direct API calls bypassing frontend restrictions: internal notes.
    assert (
        live_api_client.get(
            f"/api/v1/interactions/{note_a_id}", headers=tokens["ADMIN"]
        ).status_code
        == 200
    )
    for low_role in ("ANALYST", "SUPPORT_AGENT", "VIEWER"):
        r_note = live_api_client.get(f"/api/v1/interactions/{note_a_id}", headers=tokens[low_role])
        assert r_note.status_code in {403, 404}

    # 4. Unauthorized role escalation & org transfer.
    members_a = live_api_client.get(
        f"/api/v1/organizations/{org_a_id}/members", headers=ha_owner
    ).json()
    admin_mem_id = next(m["membership_id"] for m in members_a if m["email"] == "admin@sec5.com")
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_a_id}/invitations",
            json={"email": "esc@sec5.com", "role": "OWNER"},
            headers=tokens["ADMIN"],
        ).status_code
        == 403
    )
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_a_id}/transfer-ownership",
            json={"target_membership_id": admin_mem_id},
            headers=tokens["ADMIN"],
        ).status_code
        == 403
    )

    # 5. Unauthorized ML registration, analytics, ingestion, campaign create.
    for blocked_role in ("SUPPORT_AGENT", "VIEWER"):
        assert (
            live_api_client.post(
                "/api/v1/ml/models",
                json={
                    "model_type": "churn_classification",
                    "model_name": "Unauthorized",
                    "version": "v9.9.9",
                    "algorithm": "logistic_regression",
                    "dataset_provenance": "synthetic_test",
                    "dataset_reference": "ds",
                    "feature_schema_version": "v1.0.0",
                    "feature_definitions_version": "v1.0.0",
                },
                headers=tokens[blocked_role],
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                "/api/v1/ingestion/upload",
                data={"source_system_id": src_a.json()["id"], "dataset_type": "customers"},
                files={"file": ("u.csv", b"email,full_name\nx@y.com,X\n", "text/csv")},
                headers=tokens[blocked_role],
            ).status_code
            == 403
        )
    assert (
        live_api_client.get("/api/v1/analytics/overview", headers=tokens["VIEWER"]).status_code
        == 403
    )
    assert (
        live_api_client.get("/api/v1/analytics/overview", headers=tokens["ANALYST"]).status_code
        == 200
    )
    assert (
        live_api_client.post(
            "/api/v1/campaigns",
            json={
                "name": "Blocked Campaign",
                "campaign_type": "email",
                "objective": "retention",
            },
            headers=tokens["SUPPORT_AGENT"],
        ).status_code
        == 403
    )

    # 6. Inactive membership immediately loses access even with an active JWT.
    viewer_mem_id = next(m["membership_id"] for m in members_a if m["email"] == "viewer@sec5.com")
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE organization_memberships SET status = 'suspended' WHERE id = :id"),
            {"id": uuid.UUID(viewer_mem_id)},
        )
    assert live_api_client.get("/api/v1/customers", headers=tokens["VIEWER"]).status_code == 403

    # 7. Organization audit-log filtering & pagination (SEC-009).
    filtered_logs = live_api_client.get(
        f"/api/v1/organizations/{org_a_id}/audit-logs",
        params={"action": "campaign.created", "limit": 10, "offset": 0},
        headers=ha_owner,
    )
    assert filtered_logs.status_code == 200
    assert len(filtered_logs.json()) == 1
    assert filtered_logs.json()[0]["action"] == "campaign.created"
    paged_logs = live_api_client.get(
        f"/api/v1/organizations/{org_a_id}/audit-logs",
        params={"limit": 2, "offset": 0},
        headers=ha_owner,
    )
    assert paged_logs.status_code == 200 and len(paged_logs.json()) == 2
    # Caller without audit:read blocked.
    assert (
        live_api_client.get(
            f"/api/v1/organizations/{org_a_id}/audit-logs", headers=tokens["ANALYST"]
        ).status_code
        == 403
    )

    # 8. Client-supplied organization_id header/query cannot override JWT tenant context.
    spoof_resp = live_api_client.get(
        f"/api/v1/customers/{cust_a_id}",
        headers={**hb_owner, "X-Organization-ID": org_a_id},
        params={"organization_id": org_a_id},
    )
    assert spoof_resp.status_code == 404

    # 9. Direct PostgreSQL RLS & privilege verification under restricted `customer360_app`.
    with db_engine.connect() as conn:
        # Missing tenant context yields 0 rows on forced-RLS tables.
        cnt_none = conn.execute(text("SELECT COUNT(*) FROM customers")).scalar_one()
        assert cnt_none == 0

        # Org B tenant context sees 0 Org A customers, tickets, segments, campaigns, audit logs.
        conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": org_b_id})
        for tbl in (
            "customers",
            "interactions",
            "support_tickets",
            "customer_segments",
            "campaigns",
        ):
            assert (
                conn.execute(
                    text(f"SELECT COUNT(*) FROM {tbl} WHERE organization_id = :aid"),
                    {"aid": uuid.UUID(org_a_id)},
                ).scalar_one()
                == 0
            )
        conn.rollback()

    # Cross-tenant DELETE revoked on Phase 2-4 tables & audit_logs immutable.
    for blocked_tbl in ("customers", "orders", "transactions", "audit_logs", "campaign_events"):
        with db_engine.connect() as conn:
            with pytest.raises(ProgrammingError):
                conn.execute(text(f"DELETE FROM {blocked_tbl}"))
            conn.rollback()

    # Composite tenant FK blocks mismatched org/customer insert even when bypassing API.
    with db_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": org_b_id})
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO support_tickets (id, organization_id, customer_id, ticket_number, "
                    "subject, category, priority, status, opened_at) "
                    "VALUES (:id, :org_b, :cust_a, 'SUP-X1', 'Bad FK', 'billing', 'low', "
                    "'open', now())"
                ),
                {
                    "id": uuid.uuid4(),
                    "org_b": uuid.UUID(org_b_id),
                    "cust_a": uuid.UUID(cust_a_id),
                },
            )
        conn.rollback()
