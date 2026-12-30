"""Integration tests for FR-049 customer PII export and structured anonymization."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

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
def test_customer_pii_export_and_anonymize_full_contract(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    """Verify RBAC, tenant isolation, export contents, anonymization, and audit hygiene."""
    org_a = _register(live_api_client, email="owner@priva.com", slug="priv-org-a", name="Priv A")
    org_b = _register(live_api_client, email="owner@privb.com", slug="priv-org-b", name="Priv B")
    org_a_id = org_a["active_organization"]["id"]
    ha_owner = _headers(org_a["access_token"])
    hb_owner = _headers(org_b["access_token"])

    role_headers: dict[str, dict[str, str]] = {"OWNER": ha_owner}
    for role in (RoleName.ADMIN, RoleName.ANALYST, RoleName.SUPPORT_AGENT, RoleName.VIEWER):
        login_data = _invite_and_login(
            live_api_client,
            org_id=org_a_id,
            owner_headers=ha_owner,
            email=f"{role.value.lower()}@priva.com",
            role=role,
        )
        role_headers[role.value] = _headers(login_data["access_token"])

    # Create source system + customer with email/phone/city/country/metadata.
    src_resp = live_api_client.post(
        "/api/v1/source-systems",
        json={"name": "Priv CRM", "system_key": "priv_crm", "system_type": "crm"},
        headers=ha_owner,
    )
    assert src_resp.status_code == 201, src_resp.text
    src_id = src_resp.json()["id"]

    cust_resp = live_api_client.post(
        "/api/v1/customers",
        json={
            "full_name": "Priya Privacy",
            "first_name": "Priya",
            "last_name": "Privacy",
            "primary_email": "priya.sensitive@example.com",
            "email_verified": True,
            "primary_phone": "+14155550199",
            "country_code": "US",
            "city": "Seattle",
            "metadata_json": {"vip_note": "priya.sensitive@example.com"},
        },
        headers=ha_owner,
    )
    assert cust_resp.status_code == 201, cust_resp.text
    cust_id = cust_resp.json()["id"]

    # Add an external_id identifier, an order, and a transaction via admin_engine.
    now = datetime.now(tz=UTC)
    ext_ident_id = uuid.uuid4()
    order_id = uuid.uuid4()
    tx_id = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customer_identifiers ("
                "id, organization_id, customer_id, source_system_id, identifier_type, "
                "raw_value, normalized_value, is_verified, match_method, match_confidence"
                ") VALUES ("
                ":id, :org_id, :cust_id, :src_id, 'external_id', "
                "'CRM-9991', 'CRM-9991', true, 'exact_external_id', 1.0000)"
            ),
            {
                "id": ext_ident_id,
                "org_id": uuid.UUID(org_a_id),
                "cust_id": uuid.UUID(cust_id),
                "src_id": uuid.UUID(src_id),
            },
        )
        conn.execute(
            text(
                "INSERT INTO orders ("
                "id, organization_id, customer_id, source_system_id, external_order_id, "
                "order_status, currency_code, subtotal_amount, discount_amount, tax_amount, "
                "total_amount, ordered_at"
                ") VALUES ("
                ":id, :org_id, :cust_id, :src_id, 'ORD-PRIV-1', "
                "'paid', 'USD', :amt, 0.00, 0.00, :amt, :ts)"
            ),
            {
                "id": order_id,
                "org_id": uuid.UUID(org_a_id),
                "cust_id": uuid.UUID(cust_id),
                "src_id": uuid.UUID(src_id),
                "amt": Decimal("125.00"),
                "ts": now,
            },
        )
        conn.execute(
            text(
                "INSERT INTO transactions ("
                "id, organization_id, customer_id, order_id, source_system_id, "
                "external_transaction_id, transaction_type, status, currency_code, amount, "
                "occurred_at"
                ") VALUES ("
                ":id, :org_id, :cust_id, :order_id, :src_id, 'TX-PRIV-1', "
                "'payment', 'succeeded', 'USD', :amt, :ts)"
            ),
            {
                "id": tx_id,
                "org_id": uuid.UUID(org_a_id),
                "cust_id": uuid.UUID(cust_id),
                "order_id": order_id,
                "src_id": uuid.UUID(src_id),
                "amt": Decimal("125.00"),
                "ts": now,
            },
        )

    # Create a free-text interaction and support ticket to confirm honest manual_review_counts.
    int_resp = live_api_client.post(
        "/api/v1/interactions",
        json={
            "customer_id": cust_id,
            "interaction_type": "note",
            "visibility": "workspace",
            "subject": "Follow-up call",
            "description": "Free-text note requiring manual review",
            "occurred_at": now.isoformat(),
        },
        headers=ha_owner,
    )
    assert int_resp.status_code == 201, int_resp.text

    tkt_resp = live_api_client.post(
        "/api/v1/support-tickets",
        json={
            "customer_id": cust_id,
            "subject": "Invoice question",
            "category": "billing",
            "priority": "low",
        },
        headers=ha_owner,
    )
    assert tkt_resp.status_code == 201, tkt_resp.text

    # RBAC: ANALYST, SUPPORT_AGENT, and VIEWER must be denied export and anonymize (403).
    for denied_role in ("ANALYST", "SUPPORT_AGENT", "VIEWER"):
        exp_denied = live_api_client.get(
            f"/api/v1/customers/{cust_id}/export", headers=role_headers[denied_role]
        )
        assert exp_denied.status_code == 403, f"{denied_role} export: {exp_denied.text}"
        anon_denied = live_api_client.post(
            f"/api/v1/customers/{cust_id}/anonymize",
            json={"reason": "Unauthorized privacy test"},
            headers=role_headers[denied_role],
        )
        assert anon_denied.status_code == 403, f"{denied_role} anonymize: {anon_denied.text}"

    # Cross-tenant OWNER must receive 404 (not 403 or data leakage).
    assert (
        live_api_client.get(f"/api/v1/customers/{cust_id}/export", headers=hb_owner).status_code
        == 404
    )
    assert (
        live_api_client.post(
            f"/api/v1/customers/{cust_id}/anonymize",
            json={"reason": "Cross tenant attempt"},
            headers=hb_owner,
        ).status_code
        == 404
    )

    # ADMIN can export full customer-linked dataset.
    exp_ok = live_api_client.get(
        f"/api/v1/customers/{cust_id}/export", headers=role_headers["ADMIN"]
    )
    assert exp_ok.status_code == 200, exp_ok.text
    exported = exp_ok.json()
    assert exported["customer"]["primary_email"] == "priya.sensitive@example.com"
    assert exported["record_counts"]["identifiers"] == 3
    assert exported["record_counts"]["orders"] == 1
    assert exported["record_counts"]["transactions"] == 1
    assert exported["record_counts"]["interactions"] == 1
    assert exported["record_counts"]["support_tickets"] == 1
    assert exported["record_counts"]["support_ticket_events"] >= 1
    assert len(exported["disclosures"]) >= 1

    # Validation: reason too short -> 422.
    bad_reason = live_api_client.post(
        f"/api/v1/customers/{cust_id}/anonymize",
        json={"reason": "no"},
        headers=ha_owner,
    )
    assert bad_reason.status_code == 422

    # OWNER anonymizes customer (deliberately embed old email in reason to verify hashing).
    anon_ok = live_api_client.post(
        f"/api/v1/customers/{cust_id}/anonymize",
        json={"reason": "Erasure request for priya.sensitive@example.com"},
        headers=ha_owner,
    )
    assert anon_ok.status_code == 200, anon_ok.text
    anon = anon_ok.json()
    assert anon["customer_id"] == cust_id
    assert anon["status"] == "anonymized"
    assert anon["anonymization_token"].startswith("anon-")
    assert anon["identifiers_anonymized"] == 3
    assert anon["preserved_counts"]["orders"] == 1
    assert anon["preserved_counts"]["transactions"] == 1
    assert anon["preserved_counts"]["support_ticket_events"] >= 1
    assert anon["manual_review_counts"]["interactions"] == 1
    assert anon["manual_review_counts"]["support_tickets"] == 1
    assert len(anon["notices"]) >= 3

    # Verify structured PII is scrubbed on profile and identifiers.
    profile = live_api_client.get(f"/api/v1/customers/{cust_id}", headers=ha_owner).json()
    c_row = profile["customer"]
    assert c_row["lifecycle_status"] == "anonymized"
    assert c_row["full_name"] == f"Anonymized Customer ({anon['anonymization_token']})"
    assert c_row["first_name"] is None
    assert c_row["last_name"] is None
    assert c_row["primary_email"] is None
    assert c_row["primary_phone"] is None
    assert c_row["country_code"] is None
    assert c_row["city"] is None
    assert c_row["metadata_json"]["anonymized"] is True
    assert "priya.sensitive@example.com" not in str(c_row["metadata_json"])
    assert profile["orders"]["total_count"] == 1
    assert profile["transactions"]["total_count"] == 1

    for ident in profile["identifiers"]:
        assert ident["raw_value"].startswith(f"[ANONYMIZED:{anon['anonymization_token']}:")
        assert ident["normalized_value"].startswith(f"{anon['anonymization_token']}:")
        assert ident["is_verified"] is False
        assert ident["verification_provenance"] == "anonymized"
        assert ident["verified_at"] is None

    # Repeat anonymization -> 409 ALREADY_ANONYMIZED; PATCH after anonymize -> 409.
    repeat = live_api_client.post(
        f"/api/v1/customers/{cust_id}/anonymize",
        json={"reason": "Duplicate erasure request"},
        headers=ha_owner,
    )
    assert repeat.status_code == 409
    assert repeat.json()["error"]["code"] == "ALREADY_ANONYMIZED"

    patch_after = live_api_client.patch(
        f"/api/v1/customers/{cust_id}",
        json={"full_name": "Should Not Work"},
        headers=ha_owner,
    )
    assert patch_after.status_code == 409

    # Audit logs must contain both events with zero plaintext old PII.
    audits = live_api_client.get(
        f"/api/v1/organizations/{org_a_id}/audit-logs?limit=50", headers=ha_owner
    )
    assert audits.status_code == 200, audits.text
    items = audits.json()
    export_events = [a for a in items if a["action"] == "customer.pii_exported"]
    anon_events = [a for a in items if a["action"] == "customer.pii_anonymized"]
    assert len(export_events) == 1
    assert len(anon_events) == 1
    assert "priya.sensitive@example.com" not in str(export_events[0]["metadata_json"])
    assert "priya.sensitive@example.com" not in str(anon_events[0]["metadata_json"])
    assert "reason_sha256" in anon_events[0]["metadata_json"]

    # Export still works after anonymization so admins can verify structured erasure.
    post_exp = live_api_client.get(f"/api/v1/customers/{cust_id}/export", headers=ha_owner)
    assert post_exp.status_code == 200
    assert post_exp.json()["customer"]["primary_email"] is None
    assert post_exp.json()["record_counts"]["orders"] == 1


@pytest.mark.integration
def test_anonymize_rejects_merged_customer(live_api_client: TestClient) -> None:
    """Merged non-canonical profiles cannot be anonymized directly."""
    org = _register(live_api_client, email="owner@privm.com", slug="priv-merge", name="Priv M")
    headers = _headers(org["access_token"])

    c1 = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Survivor", "primary_email": "survivor@privm.com"},
        headers=headers,
    ).json()
    c2 = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Duplicate", "primary_email": "dup@privm.com"},
        headers=headers,
    ).json()

    merge_resp = live_api_client.post(
        f"/api/v1/customers/{c1['id']}/merge",
        json={
            "merged_customer_id": c2["id"],
            "reason": "Same person test",
            "merge_strategy": "verified_priority",
        },
        headers=headers,
    )
    assert merge_resp.status_code == 201, merge_resp.text

    anon_merged = live_api_client.post(
        f"/api/v1/customers/{c2['id']}/anonymize",
        json={"reason": "Privacy request on merged row"},
        headers=headers,
    )
    assert anon_merged.status_code == 409
    assert anon_merged.json()["error"]["code"] == "CUSTOMER_MERGED"
