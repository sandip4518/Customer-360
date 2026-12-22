"""Cross-tenant isolation, PostgreSQL RLS, append-only audit, and pool-reuse security tests."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.tenant import clear_security_context, set_tenant_context


def _register_org(client: TestClient, email: str, slug: str) -> dict[str, object]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"Owner {slug}",
            "password": "StrongPassword123",
            "organization_name": f"Org {slug}",
            "organization_slug": slug,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


@pytest.mark.integration
def test_api_cross_tenant_isolation_blocked(live_api_client: TestClient) -> None:
    org_a = _register_org(live_api_client, "a@orga.com", "org-a")
    org_b = _register_org(live_api_client, "b@orgb.com", "org-b")

    a_headers = {"Authorization": f"Bearer {org_a['access_token']}"}
    b_headers = {"Authorization": f"Bearer {org_b['access_token']}"}
    b_id = org_b["active_organization"]["id"]  # type: ignore[index]

    # Org B creates an invitation & fetches its member id.
    inv_b = live_api_client.post(
        f"/api/v1/organizations/{b_id}/invitations",
        json={"email": "newb@orgb.com", "role": "VIEWER"},
        headers=b_headers,
    )
    assert inv_b.status_code == 201
    inv_b_id = inv_b.json()["id"]
    b_members = live_api_client.get(
        f"/api/v1/organizations/{b_id}/members", headers=b_headers
    ).json()
    b_mem_id = b_members[0]["membership_id"]

    # Org A user sees ONLY Org A in /organizations.
    a_orgs = live_api_client.get("/api/v1/organizations", headers=a_headers).json()
    assert len(a_orgs) == 1
    assert a_orgs[0]["slug"] == "org-a"

    # Org A user is blocked from EVERY Org B operation.
    assert (
        live_api_client.get(f"/api/v1/organizations/{b_id}", headers=a_headers).status_code == 403
    )
    assert (
        live_api_client.patch(
            f"/api/v1/organizations/{b_id}", json={"name": "Hacked"}, headers=a_headers
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(f"/api/v1/organizations/{b_id}/members", headers=a_headers).status_code
        == 403
    )
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{b_id}/invitations/{inv_b_id}/revoke", headers=a_headers
        ).status_code
        == 403
    )
    assert (
        live_api_client.patch(
            f"/api/v1/organizations/{b_id}/members/{b_mem_id}/role",
            json={"role": "VIEWER"},
            headers=a_headers,
        ).status_code
        == 403
    )
    assert (
        live_api_client.delete(
            f"/api/v1/organizations/{b_id}/members/{b_mem_id}", headers=a_headers
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(
            f"/api/v1/organizations/{b_id}/audit-logs", headers=a_headers
        ).status_code
        == 403
    )


@pytest.mark.integration
def test_rls_enforced_for_runtime_role_and_pool_reuse(
    live_api_client: TestClient,
    test_db_url: str,
    admin_engine: Engine,
) -> None:
    org_a = _register_org(live_api_client, "rlsa@orga.com", "rls-a")
    org_b = _register_org(live_api_client, "rlsb@orgb.com", "rls-b")
    a_id = uuid.UUID(org_a["active_organization"]["id"])  # type: ignore[index]
    b_id = uuid.UUID(org_b["active_organization"]["id"])  # type: ignore[index]

    # Single-connection pool proves SET LOCAL context does not leak across pooled requests.
    pooled_engine = create_engine(test_db_url, pool_size=1, max_overflow=0, future=True)
    try:
        # Runtime role is NOT superuser and does NOT bypass RLS.
        with pooled_engine.connect() as conn:
            row = conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).fetchone()
            assert row == (False, False)

        cust_a = uuid.uuid4()
        cust_b = uuid.uuid4()
        src_a = uuid.uuid4()

        with Session(pooled_engine) as s:
            set_tenant_context(s, a_id)
            s.execute(
                text(
                    "INSERT INTO customers (id, organization_id, full_name) "
                    "VALUES (:id, :oid, 'Alice A')"
                ),
                {"id": cust_a, "oid": a_id},
            )
            s.execute(
                text(
                    "INSERT INTO source_systems "
                    "(id, organization_id, system_key, name, system_type) "
                    "VALUES (:id, :oid, 'web', 'Web', 'ecommerce')"
                ),
                {"id": src_a, "oid": a_id},
            )
            s.commit()

        with Session(pooled_engine) as s:
            set_tenant_context(s, b_id)
            s.execute(
                text(
                    "INSERT INTO customers (id, organization_id, full_name) "
                    "VALUES (:id, :oid, 'Bob B')"
                ),
                {"id": cust_b, "oid": b_id},
            )
            # Org B cannot read Org A's customer.
            visible = s.execute(text("SELECT id FROM customers")).scalars().all()
            assert visible == [cust_b]
            s.commit()

        # Reusing the exact same pooled connection with NO tenant context returns 0 rows.
        with Session(pooled_engine) as s:
            clear_security_context(s)
            assert s.execute(text("SELECT id FROM customers")).scalars().all() == []
            assert s.execute(text("SELECT id FROM audit_logs")).scalars().all() == []

        # Missing context rejects INSERT (RLS WITH CHECK).
        with Session(pooled_engine) as s:
            with pytest.raises(ProgrammingError):
                s.execute(
                    text(
                        "INSERT INTO customers (id, organization_id, full_name) "
                        "VALUES (:id, :oid, 'NoCtx')"
                    ),
                    {"id": uuid.uuid4(), "oid": a_id},
                )
            s.rollback()

        # Org A context cannot INSERT a row claiming Org B ownership.
        with Session(pooled_engine) as s:
            set_tenant_context(s, a_id)
            with pytest.raises(ProgrammingError):
                s.execute(
                    text(
                        "INSERT INTO customers (id, organization_id, full_name) "
                        "VALUES (:id, :oid, 'SpoofB')"
                    ),
                    {"id": uuid.uuid4(), "oid": b_id},
                )
            s.rollback()

        # Runtime role cannot UPDATE or DELETE audit_logs (append-only DB grant).
        with Session(pooled_engine) as s:
            set_tenant_context(s, a_id)
            with pytest.raises(ProgrammingError):
                s.execute(text("UPDATE audit_logs SET action = 'tampered'"))
            s.rollback()

        with Session(pooled_engine) as s:
            set_tenant_context(s, a_id)
            with pytest.raises(ProgrammingError):
                s.execute(text("DELETE FROM audit_logs"))
            s.rollback()

        # Runtime role cannot mutate seeded roles or CREATE TABLE in public.
        with Session(pooled_engine) as s:
            with pytest.raises(ProgrammingError):
                s.execute(text("UPDATE roles SET description = 'hacked'"))
            s.rollback()

        with Session(pooled_engine) as s:
            with pytest.raises(ProgrammingError):
                s.execute(text("CREATE TABLE illegal_table (id INT)"))
            s.rollback()

        # Composite tenant FK blocks even admin role from linking Order(Org A) -> Customer(Org B).
        with admin_engine.connect() as conn, pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO orders "
                    "(organization_id, customer_id, source_system_id, external_order_id, "
                    "order_status, currency_code, total_amount, ordered_at) "
                    "VALUES (:oid, :cid, :sid, 'ord-x', 'paid', 'USD', 10.00, now())"
                ),
                {"oid": a_id, "cid": cust_b, "sid": src_a},
            )
            conn.commit()
    finally:
        pooled_engine.dispose()
