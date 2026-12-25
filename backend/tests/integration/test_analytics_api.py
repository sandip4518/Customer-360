"""Golden integration, financial reconciliation, RBAC, and RLS tests for Phase 6 analytics."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

AS_OF = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)
AS_OF_ISO = "2026-06-15T12:00:00Z"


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


def _invite_and_accept(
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
    inv_token = inv.json()["invitation_token"]
    acc = client.post(
        "/api/v1/invitations/accept",
        json={"token": inv_token, "full_name": f"User {role}", "password": password},
    )
    assert acc.status_code == 200, acc.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "organization_slug": org_slug},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _seed_golden_commerce_fixture(admin_engine: Engine, org_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Insert isolated synthetic SQL fixture for Org A matching hand-calculated values."""
    src_id = uuid.uuid4()
    c1, c2, c3, c4, c5, c6_merged, c7, c8 = (uuid.uuid4() for _ in range(8))
    o1, o2, o3, o4, o5, o6, o7, o8, o9, o10 = (uuid.uuid4() for _ in range(10))

    with admin_engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO source_systems (
                    id, organization_id, system_key, name, system_type, is_active
                )
                VALUES (:id, :org, 'shop_test', 'Synthetic Shop', 'ecommerce', true)
                """
            ),
            {"id": src_id, "org": org_id},
        )
        cust_rows = [
            (
                c1,
                "Alice Canonical",
                "alice@example.test",
                "active",
                None,
                datetime(2026, 1, 5, tzinfo=UTC),
            ),
            (
                c2,
                "Bob Single",
                "bob@example.test",
                "active",
                None,
                datetime(2026, 1, 10, tzinfo=UTC),
            ),
            (
                c3,
                "Carol Partial",
                "carol@example.test",
                "active",
                None,
                datetime(2026, 2, 1, tzinfo=UTC),
            ),
            (c4, "Dave New", "dave@example.test", "active", None, datetime(2026, 6, 1, tzinfo=UTC)),
            (c5, "Eve Lead", "eve@example.test", "active", None, datetime(2026, 1, 15, tzinfo=UTC)),
            (c7, "Frank Anon", None, "anonymized", None, datetime(2026, 2, 10, tzinfo=UTC)),
            (
                c8,
                "Grace INR",
                "grace@example.test",
                "active",
                None,
                datetime(2026, 1, 20, tzinfo=UTC),
            ),
        ]
        for cid, name, email, status, merged_to, seen in cust_rows:
            conn.execute(
                text(
                    """
                    INSERT INTO customers (
                        id, organization_id, full_name, primary_email,
                        lifecycle_status, merged_into_customer_id, first_seen_at
                    ) VALUES (:id, :org, :name, :email, :status, :merged, :seen)
                    """
                ),
                {
                    "id": cid,
                    "org": org_id,
                    "name": name,
                    "email": email,
                    "status": status,
                    "merged": merged_to,
                    "seen": seen,
                },
            )
        # Insert merged stub AFTER canonical target c1 exists.
        conn.execute(
            text(
                """
                INSERT INTO customers (
                    id, organization_id, full_name, primary_email,
                    lifecycle_status, merged_into_customer_id, first_seen_at
                ) VALUES (
                    :id, :org, 'Alice Dup', 'alice.dup@example.test', 'merged', :target, :seen
                )
                """
            ),
            {
                "id": c6_merged,
                "org": org_id,
                "target": c1,
                "seen": datetime(2026, 1, 4, tzinfo=UTC),
            },
        )

        orders = [
            (
                o1,
                c1,
                "ORD-1",
                "paid",
                "USD",
                Decimal("100.00"),
                datetime(2026, 1, 10, 12, tzinfo=UTC),
            ),
            (
                o2,
                c1,
                "ORD-2",
                "fulfilled",
                "USD",
                Decimal("200.00"),
                datetime(2026, 4, 20, 12, tzinfo=UTC),
            ),
            (
                o3,
                c6_merged,
                "ORD-3",
                "fulfilled",
                "USD",
                Decimal("50.00"),
                datetime(2026, 2, 15, 12, tzinfo=UTC),
            ),
            (
                o4,
                c2,
                "ORD-4",
                "fulfilled",
                "USD",
                Decimal("120.00"),
                datetime(2026, 1, 20, 12, tzinfo=UTC),
            ),
            (
                o5,
                c2,
                "ORD-5",
                "paid",
                "USD",
                Decimal("80.00"),
                datetime(2026, 1, 25, 12, tzinfo=UTC),
            ),
            (
                o6,
                c3,
                "ORD-6",
                "cancelled",
                "USD",
                Decimal("500.00"),
                datetime(2026, 2, 5, 12, tzinfo=UTC),
            ),
            (
                o7,
                c3,
                "ORD-7",
                "pending",
                "USD",
                Decimal("99.00"),
                datetime(2026, 2, 6, 12, tzinfo=UTC),
            ),
            (
                o8,
                c3,
                "ORD-8",
                "partially_refunded",
                "USD",
                Decimal("60.00"),
                datetime(2026, 2, 10, 12, tzinfo=UTC),
            ),
            (
                o9,
                c4,
                "ORD-9",
                "paid",
                "USD",
                Decimal("40.00"),
                datetime(2026, 6, 5, 12, tzinfo=UTC),
            ),
            (
                o10,
                c8,
                "ORD-10",
                "paid",
                "INR",
                Decimal("5000.00"),
                datetime(2026, 1, 22, 12, tzinfo=UTC),
            ),
        ]
        for oid, cid, ext, st, cur, amt, dt in orders:
            conn.execute(
                text(
                    """
                    INSERT INTO orders (
                        id, organization_id, customer_id, source_system_id,
                        external_order_id, order_status, currency_code,
                        subtotal_amount, discount_amount, tax_amount, total_amount, ordered_at
                    ) VALUES (
                        :id, :org, :cid, :src, :ext, :st, :cur,
                        :amt, 0.00, 0.00, :amt, :dt
                    )
                    """
                ),
                {
                    "id": oid,
                    "org": org_id,
                    "cid": cid,
                    "src": src_id,
                    "ext": ext,
                    "st": st,
                    "cur": cur,
                    "amt": amt,
                    "dt": dt,
                },
            )

        txs = [
            (
                "TX-1",
                c1,
                o1,
                "payment",
                "succeeded",
                "USD",
                Decimal("100.00"),
                datetime(2026, 1, 10, 12, tzinfo=UTC),
            ),
            # TWO partial refunds on O1 to prove zero join multiplication!
            (
                "TX-2",
                c1,
                o1,
                "refund",
                "succeeded",
                "USD",
                Decimal("20.00"),
                datetime(2026, 1, 12, 12, tzinfo=UTC),
            ),
            (
                "TX-3",
                c1,
                o1,
                "refund",
                "succeeded",
                "USD",
                Decimal("10.00"),
                datetime(2026, 1, 15, 12, tzinfo=UTC),
            ),
            (
                "TX-4",
                c1,
                o2,
                "payment",
                "succeeded",
                "USD",
                Decimal("200.00"),
                datetime(2026, 4, 20, 12, tzinfo=UTC),
            ),
            (
                "TX-5",
                c1,
                o2,
                "chargeback",
                "succeeded",
                "USD",
                Decimal("50.00"),
                datetime(2026, 4, 25, 12, tzinfo=UTC),
            ),
            # Tx referencing merged stub c6_merged -> resolved to c1
            (
                "TX-6",
                c6_merged,
                o3,
                "payment",
                "succeeded",
                "USD",
                Decimal("50.00"),
                datetime(2026, 2, 15, 12, tzinfo=UTC),
            ),
            (
                "TX-7",
                c2,
                o4,
                "payment",
                "succeeded",
                "USD",
                Decimal("120.00"),
                datetime(2026, 1, 20, 12, tzinfo=UTC),
            ),
            (
                "TX-8",
                c2,
                o5,
                "payment",
                "succeeded",
                "USD",
                Decimal("80.00"),
                datetime(2026, 1, 25, 12, tzinfo=UTC),
            ),
            # Linked chargeback == order total -> excludes O5 from AOV/RPR/retention
            (
                "TX-9",
                c2,
                o5,
                "chargeback",
                "succeeded",
                "USD",
                Decimal("80.00"),
                datetime(2026, 1, 28, 12, tzinfo=UTC),
            ),
            (
                "TX-10",
                c3,
                o6,
                "payment",
                "failed",
                "USD",
                Decimal("500.00"),
                datetime(2026, 2, 5, 12, tzinfo=UTC),
            ),
            (
                "TX-11",
                c3,
                o7,
                "payment",
                "pending",
                "USD",
                Decimal("99.00"),
                datetime(2026, 2, 6, 12, tzinfo=UTC),
            ),
            (
                "TX-12",
                c4,
                o9,
                "payment",
                "succeeded",
                "USD",
                Decimal("40.00"),
                datetime(2026, 6, 5, 12, tzinfo=UTC),
            ),
            (
                "TX-13",
                c8,
                o10,
                "payment",
                "succeeded",
                "INR",
                Decimal("5000.00"),
                datetime(2026, 1, 22, 12, tzinfo=UTC),
            ),
            # Unlinked refund WITH prior USD payment (deducted)
            (
                "TX-14",
                c1,
                None,
                "refund",
                "succeeded",
                "USD",
                Decimal("15.00"),
                datetime(2026, 5, 1, 12, tzinfo=UTC),
            ),
            # Unlinked refund WITHOUT prior EUR payment (excluded from net deduction!)
            (
                "TX-15",
                c7,
                None,
                "refund",
                "succeeded",
                "EUR",
                Decimal("30.00"),
                datetime(2026, 3, 1, 12, tzinfo=UTC),
            ),
            # Ambiguous adjustment (excluded!)
            (
                "TX-16",
                c2,
                None,
                "adjustment",
                "succeeded",
                "USD",
                Decimal("25.00"),
                datetime(2026, 3, 5, 12, tzinfo=UTC),
            ),
        ]
        for ext, cid, oid, ttype, st, cur, amt, dt in txs:
            conn.execute(
                text(
                    """
                    INSERT INTO transactions (
                        id, organization_id, customer_id, order_id, source_system_id,
                        external_transaction_id, transaction_type, status,
                        currency_code, amount, occurred_at
                    ) VALUES (
                        :id, :org, :cid, :oid, :src,
                        :ext, :ttype, :st, :cur, :amt, :dt
                    )
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "org": org_id,
                    "cid": cid,
                    "oid": oid,
                    "src": src_id,
                    "ext": ext,
                    "ttype": ttype,
                    "st": st,
                    "cur": cur,
                    "amt": amt,
                    "dt": dt,
                },
            )
    return {
        "c1": c1,
        "c2": c2,
        "c3": c3,
        "c4": c4,
        "c5": c5,
        "c6_merged": c6_merged,
        "c7": c7,
        "c8": c8,
    }


def test_golden_metrics_and_reconciliation(
    live_api_client: TestClient, admin_engine: Engine
) -> None:
    auth = _register_org(
        live_api_client,
        org_name="Alpha Corp",
        slug="alpha-corp",
        email="owner.alpha@example.com",
    )
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    org_id = uuid.UUID(auth["active_organization"]["id"])
    _seed_golden_commerce_fixture(admin_engine, org_id)

    # 1. Customers
    cust = live_api_client.get(
        f"/api/v1/analytics/customers?end_at={AS_OF_ISO}&active_window_days=90", headers=headers
    )
    assert cust.status_code == 200, cust.text
    cd = cust.json()
    assert cd["total_customers"] == 7
    assert cd["anonymized_customers"] == 1
    assert cd["merged_stubs_excluded"] == 1
    assert cd["purchasing_customers"] == 5
    assert cd["active_customers"] == 2
    assert cd["inactive_customers"] == 5
    assert cd["cx_activity_status"] == "unavailable"

    # 2. AOV (multiple partial refunds on O1 must NOT multiply order value!)
    aov = live_api_client.get(f"/api/v1/analytics/aov?end_at={AS_OF_ISO}", headers=headers)
    assert aov.status_code == 200, aov.text
    aov_map = {item["currency_code"]: item for item in aov.json()["by_currency"]}
    assert set(aov_map.keys()) == {"INR", "USD"}
    assert Decimal(aov_map["USD"]["value"]) == Decimal("81.67")
    assert aov_map["USD"]["record_count"] == 6
    assert Decimal(aov_map["INR"]["value"]) == Decimal("5000.00")
    assert aov_map["INR"]["record_count"] == 1

    # 3. Historical CLV & Net Revenue (never mixes USD/INR/EUR; orphan EUR refund excluded!)
    clv = live_api_client.get(f"/api/v1/analytics/clv?end_at={AS_OF_ISO}", headers=headers)
    assert clv.status_code == 200, clv.text
    clv_map = {item["currency_code"]: item for item in clv.json()["by_currency"]}
    assert Decimal(clv_map["USD"]["value"]) == Decimal("138.33")
    assert clv_map["USD"]["record_count"] == 3
    assert Decimal(clv_map["INR"]["value"]) == Decimal("5000.00")
    assert clv_map["EUR"]["value"] is None
    assert clv_map["EUR"]["availability"] == "insufficient_data"

    # 4. Overview warnings + exact net revenue reconciliation
    ov = live_api_client.get(f"/api/v1/analytics/overview?end_at={AS_OF_ISO}", headers=headers)
    assert ov.status_code == 200, ov.text
    ovd = ov.json()
    assert ovd["default_currency"] == "USD"
    assert ovd["available_currencies"] == ["EUR", "INR", "USD"]
    rev_map = {
        item["currency_code"]: Decimal(item["value"]) for item in ovd["net_revenue_by_currency"]
    }
    assert rev_map["USD"] == Decimal("415.00")
    assert rev_map["INR"] == Decimal("5000.00")
    assert rev_map["EUR"] == Decimal("0.00")
    warning_codes = {w["code"] for w in ovd["warnings"]}
    assert {
        "PARTIAL_REFUND_WITHOUT_TX",
        "REFUND_EXCEEDS_ORDER_TOTAL",
        "UNLINKED_REFUND",
        "UNLINKED_REFUND_NO_PRIOR_PAYMENT",
        "ADJUSTMENT_SIGN_AMBIGUOUS",
        "TRANSACTIONS_ON_MERGED_IDS",
    }.issubset(warning_codes)

    # 5. Repeat Purchase Rate
    rpr = live_api_client.get(
        f"/api/v1/analytics/repeat-purchase-rate?end_at={AS_OF_ISO}", headers=headers
    )
    assert rpr.status_code == 200, rpr.text
    assert rpr.json()["purchasing_customers"] == 5
    assert rpr.json()["repeat_customers"] == 1
    assert Decimal(rpr.json()["repeat_purchase_rate_pct"]) == Decimal("20.00")

    rpr_usd = live_api_client.get(
        f"/api/v1/analytics/repeat-purchase-rate?end_at={AS_OF_ISO}&currency=USD", headers=headers
    )
    assert Decimal(rpr_usd.json()["repeat_purchase_rate_pct"]) == Decimal("25.00")

    # 6. Revenue Trends (monthly, empty buckets omitted, gross - refunds == net)
    rev = live_api_client.get(
        f"/api/v1/analytics/revenue?granularity=month&end_at={AS_OF_ISO}&currency=USD",
        headers=headers,
    )
    assert rev.status_code == 200, rev.text
    series = rev.json()["series"]
    months = [pt["period_start"][:7] for pt in series]
    # March 2026 has NO eligible order/payment/refund (only orphan/adjustment) -> omitted!
    assert months == ["2026-01", "2026-02", "2026-04", "2026-05", "2026-06"]
    for pt in series:
        assert Decimal(pt["gross_payments"]) - Decimal(pt["refunds_and_chargebacks"]) == Decimal(
            pt["net_revenue"]
        )

    # 7. Cohort Retention
    coh = live_api_client.get(f"/api/v1/analytics/retention?end_at={AS_OF_ISO}", headers=headers)
    assert coh.status_code == 200, coh.text
    cohorts = {c["cohort_month"][:7]: c for c in coh.json()["cohorts"]}
    assert cohorts["2026-01"]["cohort_size"] == 3
    m_map = {p["month_offset"]: p for p in cohorts["2026-01"]["periods"]}
    assert Decimal(m_map[0]["retention_rate_pct"]) == Decimal("100.00")
    assert Decimal(m_map[1]["retention_rate_pct"]) == Decimal("33.33")
    assert Decimal(m_map[3]["retention_rate_pct"]) == Decimal("33.33")
    assert m_map[0]["is_partial"] is False
    # June 2026 cohort is the partial current calendar month.
    assert cohorts["2026-06"]["periods"][0]["is_partial"] is True

    # 8. Descriptive Churn
    churn = live_api_client.get(f"/api/v1/analytics/churn?as_of={AS_OF_ISO}", headers=headers)
    assert churn.status_code == 200, churn.text
    ch = churn.json()
    assert ch["eligible_prior_buyers"] == 4
    assert ch["churned_customers"] == 3
    assert ch["newly_acquired_excluded"] == 1
    assert ch["unknown_activity_customers"] == 2
    assert Decimal(ch["churn_rate_pct"]) == Decimal("75.00")

    # 9. RFM (USD only — Grace INR must NOT appear!)
    rfm = live_api_client.get(
        f"/api/v1/analytics/rfm?end_at={AS_OF_ISO}&currency=USD", headers=headers
    )
    assert rfm.status_code == 200, rfm.text
    rfmd = rfm.json()
    assert rfmd["currency_code"] == "USD"
    assert rfmd["total_scored_customers"] == 4
    names = {item["full_name"] for item in rfmd["items"]}
    assert "Grace INR" not in names
    assert "Alice Canonical" in names
    alice = next(item for item in rfmd["items"] if item["full_name"] == "Alice Canonical")
    assert alice["frequency"] == 3
    assert Decimal(alice["monetary"]) == Decimal("270.00")

    segs = live_api_client.get(
        f"/api/v1/analytics/rfm/segments?end_at={AS_OF_ISO}&currency=USD", headers=headers
    )
    assert segs.status_code == 200, segs.text
    assert sum(s["customer_count"] for s in segs.json()["segments"]) == 4

    # 10. Metric definitions endpoint
    defs = live_api_client.get("/api/v1/analytics/definitions", headers=headers)
    assert defs.status_code == 200
    assert len(defs.json()["definitions"]) >= 10


def test_rbac_tenant_isolation_and_input_validation(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    org_a = _register_org(
        live_api_client,
        org_name="Tenant A",
        slug="tenant-a",
        email="owner.a@example.com",
    )
    org_b = _register_org(
        live_api_client,
        org_name="Tenant B",
        slug="tenant-b",
        email="owner.b@example.com",
    )
    org_a_id = org_a["active_organization"]["id"]
    _seed_golden_commerce_fixture(admin_engine, uuid.UUID(org_a_id))

    owner_a_token = org_a["access_token"]
    owner_b_token = org_b["access_token"]

    # RBAC matrix in Org A
    analyst_tok = _invite_and_accept(
        live_api_client,
        owner_token=owner_a_token,
        org_id=org_a_id,
        org_slug="tenant-a",
        email="analyst.a@example.com",
        role="ANALYST",
    )
    viewer_tok = _invite_and_accept(
        live_api_client,
        owner_token=owner_a_token,
        org_id=org_a_id,
        org_slug="tenant-a",
        email="viewer.a@example.com",
        role="VIEWER",
    )
    support_tok = _invite_and_accept(
        live_api_client,
        owner_token=owner_a_token,
        org_id=org_a_id,
        org_slug="tenant-a",
        email="support.a@example.com",
        role="SUPPORT_AGENT",
    )

    assert (
        live_api_client.get(
            "/api/v1/analytics/overview", headers={"Authorization": f"Bearer {analyst_tok}"}
        ).status_code
        == 200
    )
    assert (
        live_api_client.get(
            "/api/v1/analytics/overview", headers={"Authorization": f"Bearer {viewer_tok}"}
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(
            "/api/v1/analytics/overview", headers={"Authorization": f"Bearer {support_tok}"}
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(
            "/api/v1/analytics/rfm", headers={"Authorization": f"Bearer {viewer_tok}"}
        ).status_code
        == 403
    )
    assert live_api_client.get("/api/v1/analytics/overview").status_code == 401

    # Tenant B cannot see Org A's customers/revenue even with forged organization_id param!
    b_resp = live_api_client.get(
        f"/api/v1/analytics/overview?organization_id={org_a_id}&end_at={AS_OF_ISO}",
        headers={"Authorization": f"Bearer {owner_b_token}"},
    )
    assert b_resp.status_code == 200
    bd = b_resp.json()
    assert bd["customers"]["total_customers"] == 0
    assert bd["net_revenue_by_currency"] == []
    assert bd["repeat_purchase_rate"]["availability"] == "insufficient_data"
    assert bd["churn"]["availability"] == "insufficient_data"

    # Parameter validation
    bad_dates = live_api_client.get(
        "/api/v1/analytics/revenue?start_at=2026-06-01T00:00:00Z&end_at=2026-01-01T00:00:00Z",
        headers={"Authorization": f"Bearer {owner_a_token}"},
    )
    assert bad_dates.status_code == 422

    bad_cur = live_api_client.get(
        "/api/v1/analytics/aov?currency=US$!",
        headers={"Authorization": f"Bearer {owner_a_token}"},
    )
    assert bad_cur.status_code == 422

    bad_gran = live_api_client.get(
        "/api/v1/analytics/revenue?granularity=decade",
        headers={"Authorization": f"Bearer {owner_a_token}"},
    )
    assert bad_gran.status_code == 422


def test_recursive_canonical_cte_cycle_safety(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """Verify multi-hop merge chain AND forged cycle never infinite-loop PostgreSQL CTE."""
    auth = _register_org(
        live_api_client,
        org_name="Cycle Org",
        slug="cycle-org",
        email="owner.cycle@example.com",
    )
    org_id = uuid.UUID(auth["active_organization"]["id"])
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                "VALUES (:a, :org, 'A', 'active'), (:b, :org, 'B', 'active'), "
                "(:c, :org, 'C', 'active')"
            ),
            {"a": a, "b": b, "c": c, "org": org_id},
        )
        # Create an artificial 2-node merge cycle (a <-> b) and chain (c -> a).
        conn.execute(
            text(
                "UPDATE customers SET lifecycle_status='merged', "
                "merged_into_customer_id=:b WHERE id=:a"
            ),
            {"a": a, "b": b},
        )
        conn.execute(
            text(
                "UPDATE customers SET lifecycle_status='merged', "
                "merged_into_customer_id=:a WHERE id=:b"
            ),
            {"a": a, "b": b},
        )
        conn.execute(
            text(
                "UPDATE customers SET lifecycle_status='merged', "
                "merged_into_customer_id=:a WHERE id=:c"
            ),
            {"a": a, "c": c},
        )
    resp = live_api_client.get("/api/v1/analytics/customers", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["merged_stubs_excluded"] == 3
    assert resp.json()["total_customers"] == 0
    warn_map = {w["code"]: w["count"] for w in resp.json()["warnings"]}
    assert warn_map.get("UNRESOLVED_MERGE_CHAIN") == 3


def test_unlinked_refund_timestamp_order_and_currency_mismatch(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """Unlinked refund/chargeback before first payment or in wrong currency is excluded."""
    auth = _register_org(
        live_api_client,
        org_name="Refund Audit Org",
        slug="refund-audit-org",
        email="owner.refund@example.com",
    )
    org_id = uuid.UUID(auth["active_organization"]["id"])
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    src_id = uuid.uuid4()
    cust_id = uuid.uuid4()

    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, "
                "system_type, is_active) VALUES (:id, :org, 'rf_src', 'RF', 'ecommerce', true)"
            ),
            {"id": src_id, "org": org_id},
        )
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                "first_seen_at) VALUES (:id, :org, 'Time Order Cust', 'active', "
                "'2026-01-01T00:00:00Z')"
            ),
            {"id": cust_id, "org": org_id},
        )
        rows = [
            # Unlinked refund BEFORE first payment -> must NOT deduct from future payment!
            (
                "TX-PRE-REF",
                "refund",
                "USD",
                Decimal("40.00"),
                datetime(2026, 2, 1, 12, tzinfo=UTC),
            ),
            # First succeeded payment happens AFTER TX-PRE-REF
            (
                "TX-PAY",
                "payment",
                "USD",
                Decimal("100.00"),
                datetime(2026, 4, 1, 12, tzinfo=UTC),
            ),
            # Unlinked chargeback AFTER payment -> MUST deduct (-25.00)!
            (
                "TX-POST-CB",
                "chargeback",
                "USD",
                Decimal("25.00"),
                datetime(2026, 5, 1, 12, tzinfo=UTC),
            ),
            # Unlinked refund in different currency (GBP) with zero GBP payment -> excluded!
            (
                "TX-GBP-REF",
                "refund",
                "GBP",
                Decimal("15.00"),
                datetime(2026, 5, 2, 12, tzinfo=UTC),
            ),
        ]
        for ext, ttype, cur, amt, dt in rows:
            conn.execute(
                text(
                    "INSERT INTO transactions (id, organization_id, customer_id, order_id, "
                    "source_system_id, external_transaction_id, transaction_type, status, "
                    "currency_code, amount, occurred_at) VALUES (:id, :org, :cid, NULL, "
                    ":src, :ext, :tt, 'succeeded', :cur, :amt, :dt)"
                ),
                {
                    "id": uuid.uuid4(),
                    "org": org_id,
                    "cid": cust_id,
                    "src": src_id,
                    "ext": ext,
                    "tt": ttype,
                    "cur": cur,
                    "amt": amt,
                    "dt": dt,
                },
            )

    ov = live_api_client.get(f"/api/v1/analytics/overview?end_at={AS_OF_ISO}", headers=headers)
    assert ov.status_code == 200, ov.text
    data = ov.json()
    rev_map = {r["currency_code"]: Decimal(r["value"]) for r in data["net_revenue_by_currency"]}
    # USD: 100.00 - 25.00 (TX-POST-CB) = 75.00 (TX-PRE-REF excluded!)
    assert rev_map["USD"] == Decimal("75.00")
    assert rev_map["GBP"] == Decimal("0.00")
    warn_map = {w["code"]: w["count"] for w in data["warnings"]}
    assert warn_map["UNLINKED_REFUND"] == 3
    assert warn_map["UNLINKED_REFUND_NO_PRIOR_PAYMENT"] == 2


def test_canonical_merge_chain_exceeding_depth_limit(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """Merge chains deeper than 10 hops must not attribute orders to intermediate merged stubs."""
    auth = _register_org(
        live_api_client,
        org_name="Deep Chain Org",
        slug="deep-chain-org",
        email="owner.deep@example.com",
    )
    org_id = uuid.UUID(auth["active_organization"]["id"])
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    src_id = uuid.uuid4()
    chain = [uuid.uuid4() for _ in range(13)]  # chain[0]=active canonical; chain[12]=depth 12

    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_systems (id, organization_id, system_key, name, "
                "system_type, is_active) VALUES (:id, :org, 'dp_src', 'DP', 'ecommerce', true)"
            ),
            {"id": src_id, "org": org_id},
        )
        conn.execute(
            text(
                "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                "VALUES (:id, :org, 'Root Active', 'active')"
            ),
            {"id": chain[0], "org": org_id},
        )
        for i in range(1, 13):
            conn.execute(
                text(
                    "INSERT INTO customers (id, organization_id, full_name, lifecycle_status, "
                    "merged_into_customer_id) VALUES (:id, :org, :n, 'merged', :t)"
                ),
                {"id": chain[i], "org": org_id, "n": f"Hop {i}", "t": chain[i - 1]},
            )
        # Order placed on deepest node (depth 12 > 10 limit) -> unresolved!
        conn.execute(
            text(
                "INSERT INTO orders (id, organization_id, customer_id, source_system_id, "
                "external_order_id, order_status, currency_code, subtotal_amount, "
                "discount_amount, tax_amount, total_amount, ordered_at) VALUES "
                "(:id, :org, :cid, :src, 'DEEP-1', 'fulfilled', 'USD', 50.00, 0, 0, 50.00, "
                "'2026-03-01T12:00:00Z')"
            ),
            {"id": uuid.uuid4(), "org": org_id, "cid": chain[12], "src": src_id},
        )
        # Order placed within depth limit (depth 5 <= 10) -> resolves cleanly to Root Active!
        conn.execute(
            text(
                "INSERT INTO orders (id, organization_id, customer_id, source_system_id, "
                "external_order_id, order_status, currency_code, subtotal_amount, "
                "discount_amount, tax_amount, total_amount, ordered_at) VALUES "
                "(:id, :org, :cid, :src, 'OK-5', 'fulfilled', 'USD', 100.00, 0, 0, 100.00, "
                "'2026-03-05T12:00:00Z')"
            ),
            {"id": uuid.uuid4(), "org": org_id, "cid": chain[5], "src": src_id},
        )

    rpr = live_api_client.get(
        f"/api/v1/analytics/repeat-purchase-rate?end_at={AS_OF_ISO}", headers=headers
    )
    assert rpr.status_code == 200, rpr.text
    # Only Root Active (resolved from depth 5) counts — depth 12 intermediate stub excluded!
    assert rpr.json()["purchasing_customers"] == 1
    warn_map = {w["code"]: w["count"] for w in rpr.json()["warnings"]}
    # chain[11] (depth 11) and chain[12] (depth 12) exceed depth < 10 -> 2 unresolved!
    assert warn_map["UNRESOLVED_MERGE_CHAIN"] == 2

    coh = live_api_client.get(f"/api/v1/analytics/retention?end_at={AS_OF_ISO}", headers=headers)
    assert coh.status_code == 200, coh.text
    assert coh.json()["cohorts"][0]["cohort_size"] == 1

    rfm = live_api_client.get(f"/api/v1/analytics/rfm?end_at={AS_OF_ISO}", headers=headers)
    assert rfm.status_code == 200, rfm.text
    assert rfm.json()["total_scored_customers"] == 1
    assert rfm.json()["items"][0]["full_name"] == "Root Active"


def test_default_currency_non_usd_org_propagation(live_api_client: TestClient) -> None:
    """Non-USD organizations.default_currency must drive overview and default RFM selection."""
    resp = live_api_client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Mumbai Retail",
            "organization_slug": "mumbai-retail",
            "full_name": "INR Owner",
            "email": "inr.owner@example.com",
            "password": "StrongPass!1234",
            "default_currency": "INR",
        },
    )
    assert resp.status_code == 201, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    ov = live_api_client.get("/api/v1/analytics/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["default_currency"] == "INR"
    rfm = live_api_client.get("/api/v1/analytics/rfm", headers=headers)
    assert rfm.status_code == 200
    assert rfm.json()["currency_code"] == "INR"
