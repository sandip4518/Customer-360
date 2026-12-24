"""Comprehensive Phase 4 integration tests: identity resolution, reviews, merge/reversal, RLS."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.tenant import set_security_context
from app.main import create_app
from app.models.audit import AuditLog
from app.models.commerce import Order, Transaction
from app.models.customer import Customer, CustomerIdentifier, IdentityMatchReview
from app.services.identity_resolution.match_evaluator import ResolutionOutcome
from app.services.identity_resolution.normalizers import IncomingCustomerData
from app.services.identity_resolution.resolution_service import resolve_customer_record


def _register(client: TestClient, email: str, slug: str) -> dict[str, Any]:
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


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_source(client: TestClient, token: str, key: str, stype: str = "crm") -> dict[str, Any]:
    resp = client.post(
        "/api/v1/source-systems",
        json={"system_key": key, "name": f"Source {key}", "system_type": stype},
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


def _invite_and_accept(
    client: TestClient, owner_tok: str, org_id: str, org_slug: str, email: str, role: RoleName
) -> str:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        json={"email": email, "role": role.value},
        headers=_headers(owner_tok),
    )
    assert inv.status_code == 201, inv.text
    raw_token = inv.json()["invitation_token"]

    acc = client.post(
        "/api/v1/invitations/accept",
        json={
            "token": raw_token,
            "full_name": f"Member {role.value}",
            "password": "StrongPassword123",
        },
    )
    assert acc.status_code == 200, acc.text
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "StrongPassword123",
            "organization_slug": org_slug,
        },
    )
    assert login.status_code == 200, login.text
    return str(login.json()["access_token"])


@pytest.mark.integration
def test_ingestion_creates_customers_never_auto_verifies_and_flags_reviews(
    live_api_client: TestClient,
    db_engine: Engine,
) -> None:
    org = _register(live_api_client, "ing-id@acme.com", "ing-id-acme")
    tok = org["access_token"]
    oid = uuid.UUID(org["active_organization"]["id"])
    uid = uuid.UUID(org["user"]["id"])
    crm = _create_source(live_api_client, tok, "crm_main", "crm")
    ecom = _create_source(live_api_client, tok, "ecom_web", "ecommerce")

    # Pre-seed C-99 on crm_main (with NULL city) to verify Priority 1 external_id match
    # fills NULL fields without overwriting non-null full_name during ingestion.
    with Session(db_engine) as s:
        set_security_context(s, user_id=uid, org_id=oid)
        seeded = resolve_customer_record(
            s,
            organization_id=oid,
            data=IncomingCustomerData(
                external_id="C-99",
                full_name="Preseeded Name",
                email="pre99@example.org",
                country_code="IN",
            ),
            source_system_id=uuid.UUID(crm["id"]),
        )
        assert seeded.decision.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED
        s.commit()

    csv1 = (
        b"external_id,full_name,email,phone,country_code,city\n"
        b"C-1,Alice One,alice@example.com,+14155550101,US,Austin\n"
        b"C-2,Bob Two,bob@example.org,,IN,\n"
    )
    up1 = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": crm["id"], "dataset_type": "customers"},
        files={"file": ("batch1.csv", csv1, "text/csv")},
        headers=_headers(tok),
    )
    assert up1.status_code == 201, up1.text
    b1 = up1.json()
    assert b1["loaded_rows"] == 2
    assert b1["review_required_rows"] == 0

    # Confirm CSV email & phone were NOT marked verified automatically!
    cust_list = live_api_client.get("/api/v1/customers", headers=_headers(tok))
    assert cust_list.status_code == 200
    assert cust_list.json()["total"] == 3
    alice = next(c for c in cust_list.json()["items"] if c["primary_email"] == "alice@example.com")
    alice_idents = live_api_client.get(
        f"/api/v1/customers/{alice['id']}/identifiers", headers=_headers(tok)
    ).json()["items"]
    assert all(i["is_verified"] is False for i in alice_idents)

    # Second batch on SAME source:
    # - C-2 is caught by Phase 3 prior-batch source dedup (duplicate_rows == 1)
    # - C-99 matches pre-seeded customer via Priority 1 exact external_id, filling NULL city ONLY
    #   (does NOT overwrite non-null full_name!).
    csv2 = (
        b"external_id,full_name,email,phone,country_code,city\n"
        b"C-2,Bob OverwriteAttempt,bob@example.org,,IN,Pune\n"
        b"C-99,Overwrite Attempt,pre99@example.org,,IN,Pune\n"
    )
    up2 = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": crm["id"], "dataset_type": "customers"},
        files={"file": ("batch2.csv", csv2, "text/csv")},
        headers=_headers(tok),
    )
    assert up2.status_code == 201, up2.text
    assert up2.json()["loaded_rows"] == 1
    assert up2.json()["duplicate_rows"] == 1
    assert up2.json()["review_required_rows"] == 0
    c99_list = live_api_client.get(
        "/api/v1/customers/search", params={"external_id": "C-99"}, headers=_headers(tok)
    ).json()
    assert c99_list["total"] == 1
    assert c99_list["items"][0]["full_name"] == "Preseeded Name"
    assert c99_list["items"][0]["city"] == "Pune"

    # Third batch on DIFFERENT source:
    # - E-1 shares unverified email with Alice -> REVIEW_REQUIRED (shared_unverified_contact)
    # - E-2 shares exact name "Bob Two" only -> REVIEW_REQUIRED (name_similarity)
    # - E-3 completely distinct -> NEW_CUSTOMER_CREATED
    csv3 = (
        b"external_id,full_name,email,phone,country_code\n"
        b"E-1,Alice DifferentName,alice@example.com,,US\n"
        b"E-2,Bob Two,bob-new@example.net,,US\n"
        b"E-3,Clara Unique,clara@example.net,+442079460192,GB\n"
    )
    up3 = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": ecom["id"], "dataset_type": "customers"},
        files={"file": ("batch3.csv", csv3, "text/csv")},
        headers=_headers(tok),
    )
    assert up3.status_code == 201, up3.text
    b3 = up3.json()
    assert b3["total_rows"] == 3
    assert b3["loaded_rows"] == 1
    assert b3["review_required_rows"] == 2

    # Still only 4 unified customers (C-99 + C-1 + C-2 + E-3; neither review auto-merged!).
    assert live_api_client.get("/api/v1/customers", headers=_headers(tok)).json()["total"] == 4

    reviews = live_api_client.get(
        "/api/v1/identity-reviews", params={"status": "pending"}, headers=_headers(tok)
    ).json()
    assert reviews["total"] == 2
    rtypes = {r["review_type"] for r in reviews["items"]}
    assert rtypes == {"shared_unverified_contact", "name_similarity"}

    # Approve shared_unverified_contact review -> links E-1 identifier to Alice.
    email_rev = next(r for r in reviews["items"] if r["review_type"] == "shared_unverified_contact")
    detail = live_api_client.get(
        f"/api/v1/identity-reviews/{email_rev['id']}", headers=_headers(tok)
    )
    assert detail.status_code == 200
    assert len(detail.json()["candidates"]) == 1

    app_resp = live_api_client.post(
        f"/api/v1/identity-reviews/{email_rev['id']}/approve",
        json={"decision_reason": "Confirmed same person via support ticket."},
        headers=_headers(tok),
    )
    assert app_resp.status_code == 200, app_resp.text
    assert app_resp.json()["review"]["status"] == "approved"
    assert app_resp.json()["linked_customer_id"] == alice["id"]

    # Duplicate approval rejected (409).
    dup_app = live_api_client.post(
        f"/api/v1/identity-reviews/{email_rev['id']}/approve",
        json={"decision_reason": "Trying again"},
        headers=_headers(tok),
    )
    assert dup_app.status_code == 409

    # Reject name_similarity review -> creates distinct customer (now 5 customers total!).
    name_rev = next(r for r in reviews["items"] if r["review_type"] == "name_similarity")
    info_resp = live_api_client.post(
        f"/api/v1/identity-reviews/{name_rev['id']}/request-information",
        json={"decision_reason": "Need order receipt to confirm identity."},
        headers=_headers(tok),
    )
    assert info_resp.status_code == 200
    assert info_resp.json()["status"] == "needs_more_information"

    rej_resp = live_api_client.post(
        f"/api/v1/identity-reviews/{name_rev['id']}/reject",
        json={"decision_reason": "Different customers sharing a common name."},
        headers=_headers(tok),
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["review"]["status"] == "rejected"
    assert rej_resp.json()["created_customer_id"] is not None
    assert live_api_client.get("/api/v1/customers", headers=_headers(tok)).json()["total"] == 5


@pytest.mark.integration
def test_deterministic_priority_verified_email_phone_and_cross_tenant(
    live_api_client: TestClient,
    db_engine: Engine,
) -> None:
    org_a = _register(live_api_client, "pa@acme.com", "pa-acme")
    org_b = _register(live_api_client, "pb@beta.com", "pb-beta")
    oid_a = uuid.UUID(org_a["active_organization"]["id"])
    oid_b = uuid.UUID(org_b["active_organization"]["id"])
    uid_a = uuid.UUID(org_a["user"]["id"])
    uid_b = uuid.UUID(org_b["user"]["id"])

    with Session(db_engine) as s:
        set_security_context(s, user_id=uid_a, org_id=oid_a)
        r1 = resolve_customer_record(
            s,
            organization_id=oid_a,
            data=IncomingCustomerData(
                full_name="Verified Priya",
                email="priya@example.in",
                email_verified=True,
                email_verification_provenance="email_otp",
                phone="+919876543210",
                phone_verified=True,
                phone_verification_provenance="sms_otp",
            ),
        )
        assert r1.decision.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED
        cust_a = r1.customer_id
        s.commit()

        # Priority 2: Verified normalized email matches existing customer!
        set_security_context(s, user_id=uid_a, org_id=oid_a)
        r2 = resolve_customer_record(
            s,
            organization_id=oid_a,
            data=IncomingCustomerData(
                full_name="Priya Alternate",
                email="PRIYA@Example.IN",
                email_verified=True,
                email_verification_provenance="oauth",
            ),
        )
        assert r2.decision.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
        assert r2.decision.match_priority == 2
        assert r2.customer_id == cust_a
        s.commit()

        # Priority 3: Verified unambiguous E.164 phone matches existing customer!
        set_security_context(s, user_id=uid_a, org_id=oid_a)
        r3 = resolve_customer_record(
            s,
            organization_id=oid_a,
            data=IncomingCustomerData(
                full_name="Priya Phone Match",
                phone="+91 98765 43210",
                phone_verified=True,
                phone_verification_provenance="sms_otp",
            ),
        )
        assert r3.decision.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
        assert r3.decision.match_priority == 3
        assert r3.customer_id == cust_a
        s.commit()

        # Ambiguous phone (no '+' and no country hint) MUST NOT auto-match!
        set_security_context(s, user_id=uid_a, org_id=oid_a)
        r4 = resolve_customer_record(
            s,
            organization_id=oid_a,
            data=IncomingCustomerData(
                full_name="Ambiguous Phone Person",
                phone="9876543210",
                phone_verified=True,
            ),
        )
        assert r4.decision.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED
        assert r4.customer_id != cust_a
        s.commit()

        # Cross-tenant Org B with EXACT same verified email & phone creates distinct customer!
        set_security_context(s, user_id=uid_b, org_id=oid_b)
        rb = resolve_customer_record(
            s,
            organization_id=oid_b,
            data=IncomingCustomerData(
                full_name="Verified Priya Org B",
                email="priya@example.in",
                email_verified=True,
                phone="+919876543210",
                phone_verified=True,
            ),
        )
        assert rb.decision.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED
        assert rb.customer_id != cust_a
        s.commit()


@pytest.mark.integration
def test_merge_selective_reversal_ambiguity_guards_and_profile(
    live_api_client: TestClient,
    db_engine: Engine,
) -> None:
    org = _register(live_api_client, "mrg@acme.com", "mrg-acme")
    tok = org["access_token"]
    oid = uuid.UUID(org["active_organization"]["id"])
    uid = uuid.UUID(org["user"]["id"])
    src = _create_source(live_api_client, tok, "shop_a", "ecommerce")
    src_id = uuid.UUID(src["id"])

    # Create two customers (A has unverified email, B has verified email + city).
    ca = live_api_client.post(
        "/api/v1/customers",
        json={
            "full_name": "Dana Surviving",
            "primary_email": "old-dana@example.com",
            "email_verified": False,
        },
        headers=_headers(tok),
    ).json()
    cb = live_api_client.post(
        "/api/v1/customers",
        json={
            "full_name": "Dana Merged",
            "primary_email": "verified-dana@example.com",
            "email_verified": True,
            "city": "Seattle",
        },
        headers=_headers(tok),
    ).json()
    ca_id = uuid.UUID(ca["id"])
    cb_id = uuid.UUID(cb["id"])

    # Seed pre-merge Order & Transaction on customer B directly.
    with Session(db_engine) as s:
        set_security_context(s, user_id=uid, org_id=oid)
        order_b = Order(
            organization_id=oid,
            customer_id=cb_id,
            source_system_id=src_id,
            external_order_id="ORD-PRE-B",
            order_status="paid",
            currency_code="USD",
            total_amount=Decimal("125.50"),
            ordered_at=datetime.now(tz=UTC),
        )
        s.add(order_b)
        s.flush()
        tx_b = Transaction(
            organization_id=oid,
            customer_id=cb_id,
            order_id=order_b.id,
            source_system_id=src_id,
            external_transaction_id="TX-PRE-B",
            transaction_type="payment",
            status="succeeded",
            currency_code="USD",
            amount=Decimal("125.50"),
            occurred_at=datetime.now(tz=UTC),
        )
        s.add(tx_b)
        s.commit()

    # Self-merge rejected (409).
    self_m = live_api_client.post(
        f"/api/v1/customers/{ca['id']}/merge",
        json={"merged_customer_id": ca["id"], "reason": "Self merge test"},
        headers=_headers(tok),
    )
    assert self_m.status_code == 409
    assert self_m.json()["error"]["code"] == "SELF_MERGE"

    # Merge B into A using verified_priority.
    merge_resp = live_api_client.post(
        f"/api/v1/customers/{ca['id']}/merge",
        json={
            "merged_customer_id": cb["id"],
            "reason": "Verified duplicate customer account",
            "merge_strategy": "verified_priority",
        },
        headers=_headers(tok),
    )
    assert merge_resp.status_code == 201, merge_resp.text
    mh = merge_resp.json()
    merge_id = mh["id"]
    assert mh["is_reversed"] is False
    assert (
        mh["after_snapshot_json"]["surviving_after"]["primary_email"] == "verified-dana@example.com"
    )
    assert mh["after_snapshot_json"]["surviving_after"]["city"] == "Seattle"
    assert len(mh["after_snapshot_json"]["unresolved_conflicts"]) >= 1

    # Already merged rejected (409).
    again = live_api_client.post(
        f"/api/v1/customers/{ca['id']}/merge",
        json={"merged_customer_id": cb["id"], "reason": "Duplicate merge attempt"},
        headers=_headers(tok),
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ALREADY_MERGED"

    # Merged customer row preserved (never deleted!) with merged_into pointer.
    cb_prof = live_api_client.get(f"/api/v1/customers/{cb['id']}", headers=_headers(tok)).json()
    assert cb_prof["customer"]["lifecycle_status"] == "merged"
    assert cb_prof["customer"]["merged_into_customer_id"] == ca["id"]

    # Unified profile on A shows reassigned order, tx, sources, identifiers & NO fake CX/ML.
    prof_a = live_api_client.get(f"/api/v1/customers/{ca['id']}", headers=_headers(tok)).json()
    assert prof_a["orders"]["total_count"] == 1
    assert prof_a["transactions"]["total_count"] == 1
    assert prof_a["data_quality"]["verified_identifiers"] == 1
    assert prof_a["data_quality"]["source_count"] == 1
    for forbidden in ("support_tickets", "interactions", "campaigns", "predictions", "segments"):
        assert forbidden not in prof_a

    # Add a POST-MERGE order directly on surviving customer A — reversal MUST NOT move this!
    with Session(db_engine) as s:
        set_security_context(s, user_id=uid, org_id=oid)
        post_order = Order(
            organization_id=oid,
            customer_id=ca_id,
            source_system_id=src_id,
            external_order_id="ORD-POST-A",
            order_status="paid",
            currency_code="USD",
            total_amount=Decimal("42.00"),
            ordered_at=datetime.now(tz=UTC),
        )
        s.add(post_order)
        s.commit()

    # Reverse merge cleanly!
    rev = live_api_client.post(
        f"/api/v1/customer-merges/{merge_id}/reverse",
        json={"reason": "Confirmed two distinct household members"},
        headers=_headers(tok),
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["is_reversed"] is True
    assert rev.json()["reversal_reason"] == "Confirmed two distinct household members"

    # Double reversal rejected (409).
    rev2 = live_api_client.post(
        f"/api/v1/customer-merges/{merge_id}/reverse",
        json={"reason": "Second attempt"},
        headers=_headers(tok),
    )
    assert rev2.status_code == 409
    assert rev2.json()["error"]["code"] == "MERGE_ALREADY_REVERSED"

    # Nonexistent merge reversal -> 404.
    assert (
        live_api_client.post(
            f"/api/v1/customer-merges/{uuid.uuid4()}/reverse",
            json={"reason": "Missing"},
            headers=_headers(tok),
        ).status_code
        == 404
    )

    # Post-merge order stayed on A; pre-merge order/tx restored to B; original fields restored!
    prof_a_after = live_api_client.get(
        f"/api/v1/customers/{ca['id']}", headers=_headers(tok)
    ).json()
    prof_b_after = live_api_client.get(
        f"/api/v1/customers/{cb['id']}", headers=_headers(tok)
    ).json()
    assert prof_a_after["customer"]["primary_email"] == "old-dana@example.com"
    assert prof_a_after["customer"]["city"] is None
    assert prof_a_after["orders"]["total_count"] == 1
    assert prof_a_after["orders"]["recent"][0]["external_order_id"] == "ORD-POST-A"
    assert prof_b_after["customer"]["lifecycle_status"] == "active"
    assert prof_b_after["customer"]["merged_into_customer_id"] is None
    assert prof_b_after["orders"]["total_count"] == 1
    assert prof_b_after["orders"]["recent"][0]["external_order_id"] == "ORD-PRE-B"
    assert prof_b_after["transactions"]["total_count"] == 1

    # Verify audit logs contain zero raw emails/names.
    with Session(db_engine) as s:
        set_security_context(s, user_id=uid, org_id=oid)
        logs = (
            s.execute(
                select(AuditLog).where(
                    AuditLog.organization_id == oid,
                    AuditLog.action.in_(("customer.merged", "customer.merge_reversed")),
                )
            )
            .scalars()
            .all()
        )
        assert len(logs) == 2
        serialized = str([log.metadata_json for log in logs])
        assert "verified-dana@example.com" not in serialized
        assert "old-dana@example.com" not in serialized


@pytest.mark.integration
def test_reversal_rejected_after_conflicting_post_merge_edit(
    live_api_client: TestClient,
) -> None:
    org = _register(live_api_client, "amb@acme.com", "amb-acme")
    tok = org["access_token"]

    ca = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Survive"},
        headers=_headers(tok),
    ).json()
    cb = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Merged", "city": "Boston"},
        headers=_headers(tok),
    ).json()
    mh = live_api_client.post(
        f"/api/v1/customers/{ca['id']}/merge",
        json={"merged_customer_id": cb["id"], "reason": "Merge to test post-edit guard"},
        headers=_headers(tok),
    ).json()
    # Edit field `city` that was changed by the merge -> reversal becomes ambiguous!
    upd = live_api_client.patch(
        f"/api/v1/customers/{ca['id']}",
        json={"city": "Chicago"},
        headers=_headers(tok),
    )
    assert upd.status_code == 200
    rev = live_api_client.post(
        f"/api/v1/customer-merges/{mh['id']}/reverse",
        json={"reason": "Attempt unsafe reversal"},
        headers=_headers(tok),
    )
    assert rev.status_code == 409
    assert rev.json()["error"]["code"] == "REVERSAL_AMBIGUOUS"


@pytest.mark.integration
def test_concurrent_merge_deadlock_free(
    integration_settings: Settings,
    live_api_client: TestClient,
) -> None:
    org = _register(live_api_client, "conc@acme.com", "conc-acme")
    tok = org["access_token"]
    ca = live_api_client.post(
        "/api/v1/customers", json={"full_name": "Alpha"}, headers=_headers(tok)
    ).json()
    cb = live_api_client.post(
        "/api/v1/customers", json={"full_name": "Beta"}, headers=_headers(tok)
    ).json()

    def _call_merge(surv: str, mrg: str) -> int:
        thread_app = create_app(settings=integration_settings)
        with TestClient(thread_app, raise_server_exceptions=False) as c:
            r = c.post(
                f"/api/v1/customers/{surv}/merge",
                json={"merged_customer_id": mrg, "reason": "Concurrent race test"},
                headers=_headers(tok),
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_call_merge, ca["id"], cb["id"])
        f2 = pool.submit(_call_merge, cb["id"], ca["id"])
        statuses = sorted([f1.result(), f2.result()])

    # Exactly ONE merge succeeds (201), the competing one fails cleanly (409 ALREADY_MERGED).
    assert statuses == [201, 409]


@pytest.mark.integration
def test_cross_tenant_rbac_search_sqli_and_rls(
    live_api_client: TestClient,
    db_engine: Engine,
) -> None:
    org_a = _register(live_api_client, "ta@acme.com", "ta-acme")
    org_b = _register(live_api_client, "tb@beta.com", "tb-beta")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]
    oid_a = org_a["active_organization"]["id"]

    viewer_tok = _invite_and_accept(
        live_api_client, tok_a, oid_a, "ta-acme", "viewer@acme.com", RoleName.VIEWER
    )
    analyst_tok = _invite_and_accept(
        live_api_client, tok_a, oid_a, "ta-acme", "analyst@acme.com", RoleName.ANALYST
    )

    ca = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Secret Tenant A Customer", "primary_email": "secret-a@acme.com"},
        headers=_headers(tok_a),
    ).json()
    cb = live_api_client.post(
        "/api/v1/customers",
        json={"full_name": "Other Customer", "primary_email": "other-a@acme.com"},
        headers=_headers(tok_a),
    ).json()

    # Cross-tenant Org B cannot read, update, merge, or search Org A customers.
    assert (
        live_api_client.get(f"/api/v1/customers/{ca['id']}", headers=_headers(tok_b)).status_code
        == 404
    )
    assert (
        live_api_client.patch(
            f"/api/v1/customers/{ca['id']}", json={"city": "Hack"}, headers=_headers(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.post(
            f"/api/v1/customers/{ca['id']}/merge",
            json={"merged_customer_id": cb["id"], "reason": "Cross tenant attempt"},
            headers=_headers(tok_b),
        ).status_code
        == 404
    )
    assert (
        live_api_client.get(
            "/api/v1/customers/search", params={"q": "secret-a"}, headers=_headers(tok_b)
        ).json()["total"]
        == 0
    )

    # RBAC checks for VIEWER & ANALYST.
    assert live_api_client.get("/api/v1/customers", headers=_headers(viewer_tok)).status_code == 200
    assert (
        live_api_client.post(
            "/api/v1/customers", json={"full_name": "No"}, headers=_headers(viewer_tok)
        ).status_code
        == 403
    )
    assert (
        live_api_client.get("/api/v1/identity-reviews", headers=_headers(viewer_tok)).status_code
        == 403
    )
    assert (
        live_api_client.get("/api/v1/identity-reviews", headers=_headers(analyst_tok)).status_code
        == 200
    )
    assert (
        live_api_client.post(
            f"/api/v1/customers/{ca['id']}/merge",
            json={"merged_customer_id": cb["id"], "reason": "Analyst forbidden"},
            headers=_headers(analyst_tok),
        ).status_code
        == 403
    )

    # SQL injection payload in search is strictly parameterized.
    sqli = live_api_client.get(
        "/api/v1/customers/search",
        params={"q": "' OR 1=1 --"},
        headers=_headers(tok_a),
    )
    assert sqli.status_code == 200
    assert sqli.json()["total"] == 0

    # Direct DB check with restricted customer360_app role: no tenant context returns 0 rows.
    sf = sessionmaker(bind=db_engine)
    with sf() as s:
        assert s.execute(select(Customer)).all() == []
        assert s.execute(select(CustomerIdentifier)).all() == []
        assert s.execute(select(IdentityMatchReview)).all() == []
        assert s.execute(text("SELECT count(*) FROM customer_merge_history")).scalar_one() == 0
