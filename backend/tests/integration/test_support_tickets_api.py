"""Integration tests for Phase 8 Stage 4: support tickets lifecycle, append-only events,
RBAC across all 5 roles, forced RLS, interaction linking, customer history & CSV/XLSX import."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError


def _register_org(client: TestClient, *, email: str, slug: str, name: str) -> dict[str, Any]:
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


def _invite_and_login(
    client: TestClient,
    *,
    admin_token: str,
    org_id: str,
    org_slug: str,
    email: str,
    role_name: str,
) -> tuple[str, str]:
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
    body = login.json()
    return str(body["access_token"]), str(body["user"]["id"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_customer(client: TestClient, token: str, name: str, email: str) -> str:
    resp = client.post(
        "/api/v1/customers",
        headers=_auth(token),
        json={"full_name": name, "primary_email": email},
    )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


def _create_source(client: TestClient, token: str, key: str) -> str:
    resp = client.post(
        "/api/v1/source-systems",
        headers=_auth(token),
        json={"system_key": key, "name": f"Source {key}", "system_type": "support"},
    )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


@pytest.mark.integration
def test_ticket_lifecycle_optimistic_lock_events_and_audit_minimization(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    slug = f"org-tkt-{uuid.uuid4().hex[:6]}"
    org = _register_org(live_api_client, email="tkt-own@example.com", slug=slug, name="Org TKT")
    tok = str(org["access_token"])
    oid = str(org["active_organization"]["id"])
    sa_tok, sa_uid = _invite_and_login(
        live_api_client,
        admin_token=tok,
        org_id=oid,
        org_slug=slug,
        email="tkt-sa@example.com",
        role_name="SUPPORT_AGENT",
    )
    cid = _create_customer(live_api_client, tok, "Alice Ticket", "alice-t@example.com")

    # Create two tickets -> sequential org-scoped ticket numbers SUP-000001, SUP-000002
    secret_desc = "CONFIDENTIAL_TICKET_BODY_XYZ"
    r1 = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(sa_tok),
        json={
            "customer_id": cid,
            "subject": "Login SSO failure",
            "description": secret_desc,
            "category": "technical",
            "priority": "high",
            "channel": "email",
        },
    )
    assert r1.status_code == 201, r1.text
    t1 = r1.json()
    assert t1["ticket_number"] == "SUP-000001"
    assert t1["status"] == "open"
    assert t1["version"] == 1
    tid = str(t1["id"])

    r2 = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(sa_tok),
        json={"customer_id": cid, "subject": "Invoice question", "category": "billing"},
    )
    assert r2.status_code == 201
    assert r2.json()["ticket_number"] == "SUP-000002"

    # PATCH forbids status field -> 422
    assert (
        live_api_client.patch(
            f"/api/v1/support-tickets/{tid}",
            headers=_auth(sa_tok),
            json={"status": "closed"},
        ).status_code
        == 422
    )

    # Cannot close directly from open -> 409 INVALID_STATUS_TRANSITION
    bad_close = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/close",
        headers=_auth(sa_tok),
        json={},
    )
    assert bad_close.status_code == 409
    assert bad_close.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # Update priority + category -> version increments to 2
    upd = live_api_client.patch(
        f"/api/v1/support-tickets/{tid}",
        headers=_auth(sa_tok),
        json={"priority": "urgent", "category": "account", "expected_version": 1},
    )
    assert upd.status_code == 200 and upd.json()["version"] == 2

    # Stale expected_version -> 409 VERSION_CONFLICT
    stale = live_api_client.patch(
        f"/api/v1/support-tickets/{tid}",
        headers=_auth(sa_tok),
        json={"priority": "low", "expected_version": 1},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    # Assign & unassign
    asg = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/assign",
        headers=_auth(sa_tok),
        json={"assigned_to_user_id": sa_uid, "expected_version": 2},
    )
    assert asg.status_code == 200 and asg.json()["assigned_to_user_id"] == sa_uid
    unasg = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/assign",
        headers=_auth(sa_tok),
        json={"assigned_to_user_id": None, "expected_version": 3},
    )
    assert unasg.status_code == 200 and unasg.json()["assigned_to_user_id"] is None

    # Operational transitions: open -> in_progress -> pending -> in_progress
    for next_st in ("in_progress", "pending", "in_progress"):
        tr = live_api_client.post(
            f"/api/v1/support-tickets/{tid}/status",
            headers=_auth(sa_tok),
            json={"status": next_st},
        )
        assert tr.status_code == 200 and tr.json()["status"] == next_st

    # Resolve -> reopen (clears resolved_at/summary, keeps events) -> resolve -> close
    res = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/resolve",
        headers=_auth(sa_tok),
        json={"resolution_summary": "Reset SAML certificate."},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"
    assert res.json()["resolved_at"] is not None

    reop = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/reopen",
        headers=_auth(sa_tok),
        json={"reason": "Customer reports recurrence."},
    )
    assert reop.status_code == 200
    assert reop.json()["status"] == "open"
    assert reop.json()["resolved_at"] is None
    assert reop.json()["resolution_summary"] is None

    res2 = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/resolve",
        headers=_auth(sa_tok),
        json={"resolution_summary": "Updated IdP metadata permanently."},
    )
    assert res2.status_code == 200

    cl = live_api_client.post(
        f"/api/v1/support-tickets/{tid}/close",
        headers=_auth(sa_tok),
        json={"reason": "Confirmed fixed by customer."},
    )
    assert cl.status_code == 200 and cl.json()["closed_at"] is not None

    # Closed ticket rejects further edits & reopen -> 409
    assert (
        live_api_client.patch(
            f"/api/v1/support-tickets/{tid}",
            headers=_auth(sa_tok),
            json={"priority": "low"},
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            f"/api/v1/support-tickets/{tid}/reopen",
            headers=_auth(sa_tok),
            json={"reason": "Try reopen closed"},
        ).status_code
        == 409
    )

    # Filters & search by ticket_number and subject
    assert (
        live_api_client.get(
            "/api/v1/support-tickets",
            headers=_auth(tok),
            params={"q": "SUP-000001"},
        ).json()["total"]
        == 1
    )
    assert (
        live_api_client.get(
            "/api/v1/support-tickets",
            headers=_auth(tok),
            params={"status": "open", "unassigned_only": True},
        ).json()["total"]
        == 1
    )

    # Verify append-only event sequence contains created, priority, category, assigned,
    # unassigned, status_changed, resolved (x2), reopened, closed.
    ev_resp = live_api_client.get(
        f"/api/v1/support-tickets/{tid}/events",
        headers=_auth(tok),
        params={"page_size": 50},
    )
    assert ev_resp.status_code == 200
    ev_types = [e["event_type"] for e in ev_resp.json()["items"]]
    for expected in (
        "created",
        "priority_changed",
        "category_changed",
        "assigned",
        "unassigned",
        "status_changed",
        "resolved",
        "reopened",
        "closed",
    ):
        assert expected in ev_types, f"Missing {expected} in {ev_types}"
    assert secret_desc not in ev_resp.text

    # Audit log PII minimization
    with admin_engine.connect() as conn:
        metas = conn.execute(
            text(
                "SELECT metadata_json::text FROM audit_logs "
                "WHERE organization_id = :oid AND action LIKE 'support_ticket.%'"
            ),
            {"oid": uuid.UUID(oid)},
        ).fetchall()
    assert len(metas) >= 10
    for (m,) in metas:
        assert secret_desc not in m
        assert "Login SSO failure" not in m


@pytest.mark.integration
def test_five_role_rbac_and_cross_tenant_isolation(
    live_api_client: TestClient,
) -> None:
    slug_a = f"tkt-rbac-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"tkt-rbac-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="rb-a@example.com", slug=slug_a, name="RB A")
    org_b = _register_org(live_api_client, email="rb-b@example.com", slug=slug_b, name="RB B")
    oid_a = str(org_a["active_organization"]["id"])
    owner_a = str(org_a["access_token"])
    owner_b = str(org_b["access_token"])
    uid_b = str(org_b["user"]["id"])

    admin_a, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_a,
        org_id=oid_a,
        org_slug=slug_a,
        email="rb-adm@example.com",
        role_name="ADMIN",
    )
    analyst_a, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_a,
        org_id=oid_a,
        org_slug=slug_a,
        email="rb-an@example.com",
        role_name="ANALYST",
    )
    support_a, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_a,
        org_id=oid_a,
        org_slug=slug_a,
        email="rb-sa@example.com",
        role_name="SUPPORT_AGENT",
    )
    viewer_a, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_a,
        org_id=oid_a,
        org_slug=slug_a,
        email="rb-vw@example.com",
        role_name="VIEWER",
    )

    cid_a = _create_customer(live_api_client, owner_a, "RB Cust A", "rbca@example.com")
    cid_b = _create_customer(live_api_client, owner_b, "RB Cust B", "rbcb@example.com")

    created = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(admin_a),
        json={"customer_id": cid_a, "subject": "RBAC check ticket"},
    )
    assert created.status_code == 201
    tid = str(created.json()["id"])

    # Cross-org assignee rejected
    assert (
        live_api_client.post(
            f"/api/v1/support-tickets/{tid}/assign",
            headers=_auth(owner_a),
            json={"assigned_to_user_id": uid_b},
        ).status_code
        == 422
    )
    # Cross-org customer rejected
    assert (
        live_api_client.post(
            "/api/v1/support-tickets",
            headers=_auth(owner_a),
            json={"customer_id": cid_b, "subject": "Cross tenant cust"},
        ).status_code
        == 404
    )

    # Read allowed for all 5 org A roles; denied (404) for org B
    for tok in (owner_a, admin_a, analyst_a, support_a, viewer_a):
        assert (
            live_api_client.get(f"/api/v1/support-tickets/{tid}", headers=_auth(tok)).status_code
            == 200
        )
    assert (
        live_api_client.get(f"/api/v1/support-tickets/{tid}", headers=_auth(owner_b)).status_code
        == 404
    )
    assert (
        live_api_client.get(
            f"/api/v1/support-tickets/{tid}/events", headers=_auth(owner_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.get(
            f"/api/v1/customers/{cid_a}/support-tickets", headers=_auth(owner_b)
        ).status_code
        == 404
    )

    # Event history: allowed for OWNER/ADMIN/ANALYST/SUPPORT_AGENT, forbidden (403) for VIEWER
    for tok in (owner_a, admin_a, analyst_a, support_a):
        assert (
            live_api_client.get(
                f"/api/v1/support-tickets/{tid}/events", headers=_auth(tok)
            ).status_code
            == 200
        )
    assert (
        live_api_client.get(
            f"/api/v1/support-tickets/{tid}/events", headers=_auth(viewer_a)
        ).status_code
        == 403
    )

    # Mutations: forbidden (403) for ANALYST and VIEWER
    for tok in (analyst_a, viewer_a):
        assert (
            live_api_client.post(
                "/api/v1/support-tickets",
                headers=_auth(tok),
                json={"customer_id": cid_a, "subject": "Denied"},
            ).status_code
            == 403
        )
        assert (
            live_api_client.patch(
                f"/api/v1/support-tickets/{tid}",
                headers=_auth(tok),
                json={"priority": "urgent"},
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                f"/api/v1/support-tickets/{tid}/assign",
                headers=_auth(tok),
                json={"assigned_to_user_id": None},
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                f"/api/v1/support-tickets/{tid}/resolve",
                headers=_auth(tok),
                json={"resolution_summary": "Denied resolve"},
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                f"/api/v1/support-tickets/{tid}/close",
                headers=_auth(tok),
                json={},
            ).status_code
            == 403
        )

    # SUPPORT_AGENT allowed operational actions
    assert (
        live_api_client.patch(
            f"/api/v1/support-tickets/{tid}",
            headers=_auth(support_a),
            json={"priority": "high"},
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_interaction_linking_and_customer_history_integration(
    live_api_client: TestClient,
) -> None:
    slug_a = f"tkt-lnk-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"tkt-lnk-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="ln-a@example.com", slug=slug_a, name="LN A")
    org_b = _register_org(live_api_client, email="ln-b@example.com", slug=slug_b, name="LN B")
    tok_a = str(org_a["access_token"])
    tok_b = str(org_b["access_token"])
    c1 = _create_customer(live_api_client, tok_a, "Cust One", "c1-ln@example.com")
    c2 = _create_customer(live_api_client, tok_a, "Cust Two", "c2-ln@example.com")
    cb = _create_customer(live_api_client, tok_b, "Cust B", "cb-ln@example.com")

    t1 = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(tok_a),
        json={"customer_id": c1, "subject": "Shipping delay", "channel": "chat"},
    ).json()
    tb = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(tok_b),
        json={"customer_id": cb, "subject": "Other tenant ticket"},
    ).json()
    now = datetime.now(tz=UTC)

    # Valid link for same customer
    i_ok = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        json={
            "customer_id": c1,
            "interaction_type": "support_interaction",
            "support_ticket_id": t1["id"],
            "channel": "chat",
            "subject": "Chat about shipping",
            "occurred_at": now.isoformat(),
        },
    )
    assert i_ok.status_code == 201, i_ok.text
    assert i_ok.json()["support_ticket_id"] == t1["id"]

    # Cross-customer ticket link rejected -> 422
    assert (
        live_api_client.post(
            "/api/v1/interactions",
            headers=_auth(tok_a),
            json={
                "customer_id": c2,
                "interaction_type": "support_interaction",
                "support_ticket_id": t1["id"],
                "occurred_at": now.isoformat(),
            },
        ).status_code
        == 422
    )
    # Cross-tenant ticket link rejected -> 404
    assert (
        live_api_client.post(
            "/api/v1/interactions",
            headers=_auth(tok_a),
            json={
                "customer_id": c1,
                "interaction_type": "support_interaction",
                "support_ticket_id": tb["id"],
                "occurred_at": now.isoformat(),
            },
        ).status_code
        == 404
    )

    # Filter interactions by support_ticket_id
    by_t = live_api_client.get(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        params={"support_ticket_id": t1["id"]},
    )
    assert by_t.status_code == 200 and by_t.json()["total"] == 1

    # Customer history includes BOTH support_ticket and linked interaction without duplication
    hist = live_api_client.get(
        f"/api/v1/customers/{c1}/history",
        headers=_auth(tok_a),
        params={"event_types": "support_ticket,interaction"},
    )
    assert hist.status_code == 200
    ev_types = sorted(e["event_type"] for e in hist.json()["items"])
    assert ev_types == ["interaction", "support_ticket"]
    tkt_entry = next(e for e in hist.json()["items"] if e["event_type"] == "support_ticket")
    assert t1["ticket_number"] in tkt_entry["summary"]

    # Customer tickets endpoint
    ct = live_api_client.get(f"/api/v1/customers/{c1}/support-tickets", headers=_auth(tok_a))
    assert ct.status_code == 200 and ct.json()["total"] == 1

    # Unlink ticket from interaction
    unlnk = live_api_client.patch(
        f"/api/v1/interactions/{i_ok.json()['id']}",
        headers=_auth(tok_a),
        json={"support_ticket_id": None},
    )
    assert unlnk.status_code == 200 and unlnk.json()["support_ticket_id"] is None


@pytest.mark.integration
def test_support_ticket_csv_and_xlsx_ingestion_idempotency_and_rbac(
    live_api_client: TestClient,
) -> None:
    slug = f"tkt-ing-{uuid.uuid4().hex[:6]}"
    org = _register_org(live_api_client, email="ti@example.com", slug=slug, name="Org TI")
    tok = str(org["access_token"])
    oid = str(org["active_organization"]["id"])
    sa_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=tok,
        org_id=oid,
        org_slug=slug,
        email="ti-sa@example.com",
        role_name="SUPPORT_AGENT",
    )
    src_id = _create_source(live_api_client, tok, "zendesk_main")

    # Seed customer via CSV upload (regression check)
    cust_csv = b"external_id,full_name,email\nEXT-T1,Eve Support,eve.s@example.com\n"
    r_c = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={"file": ("customers.csv", cust_csv, "text/csv")},
    )
    assert r_c.status_code == 201 and r_c.json()["loaded_rows"] == 1

    # SUPPORT_AGENT lacks support_tickets:import (and ingestion:upload) -> 403
    tkt_csv = (
        b"external_ticket_id,external_customer_id,subject,status,priority,channel,"
        b"opened_at,resolved_at\n"
        b"ZD-1,EXT-T1,Waiting ticket,waiting,normal,email,2026-06-01T10:00:00Z,\n"
        b"ZD-2,EXT-T1,Resolved ticket,resolved,high,chat,"
        b"2026-06-01T08:00:00Z,2026-06-02T09:00:00Z\n"
        b"ZD-3,EXT-T1,Closed ticket,closed,urgent,phone,2026-06-01T07:00:00Z,\n"
        b"ZD-MISS-CUST,EXT-UNKNOWN,Missing cust,open,low,email,2026-06-01T10:00:00Z,\n"
        b"ZD-BAD-RES,EXT-T1,Resolved no date,resolved,medium,email,2026-06-01T10:00:00Z,\n"
        b"ZD-INV-DATE,EXT-T1,Resolved before open,resolved,low,email,"
        b"2026-06-05T10:00:00Z,2026-06-01T10:00:00Z\n"
    )
    assert (
        live_api_client.post(
            "/api/v1/ingestion/upload",
            headers=_auth(sa_tok),
            data={"source_system_id": src_id, "dataset_type": "support_tickets"},
            files={"file": ("tickets.csv", tkt_csv, "text/csv")},
        ).status_code
        == 403
    )

    # Upload CSV: 3 valid (waiting->pending, normal->medium, closed fallback) + 3 invalid.
    r_up = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "support_tickets"},
        files={"file": ("tickets.csv", tkt_csv, "text/csv")},
    )
    assert r_up.status_code == 201, r_up.text
    b_body = r_up.json()
    assert b_body["status"] == "completed_with_errors"
    assert b_body["loaded_rows"] == 3
    assert b_body["failed_rows"] == 3

    val_sum = live_api_client.get(
        f"/api/v1/ingestion/batches/{b_body['id']}/validation-summary",
        headers=_auth(tok),
    )
    assert val_sum.status_code == 200
    assert val_sum.json()["quality_summary"]["support_ticket_ingestion"]["tickets_loaded"] == 3

    # Verify normalized status/priority & imported event provenance
    listed = live_api_client.get("/api/v1/support-tickets", headers=_auth(tok)).json()["items"]
    by_ext = {item["source_record_id"]: item for item in listed}
    assert by_ext["ZD-1"]["status"] == "pending" and by_ext["ZD-1"]["priority"] == "medium"
    assert by_ext["ZD-2"]["status"] == "resolved" and by_ext["ZD-2"]["resolved_at"] is not None
    assert by_ext["ZD-3"]["status"] == "closed"
    assert by_ext["ZD-3"]["provenance_json"]["closed_at_source"] == "opened_at_fallback"

    evs = live_api_client.get(
        f"/api/v1/support-tickets/{by_ext['ZD-1']['id']}/events",
        headers=_auth(tok),
    ).json()["items"]
    assert evs[0]["event_type"] == "imported"
    assert evs[0]["metadata_json"]["source"] == "ingestion_upload"

    # Duplicate upload (different filename) -> idempotent batch return
    r_dup = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "support_tickets"},
        files={"file": ("tickets_copy.csv", tkt_csv, "text/csv")},
    )
    assert r_dup.status_code in (200, 201)
    assert r_dup.json()["is_duplicate_upload"] is True

    # Retry batch safely without duplicating loaded tickets
    r_retry = live_api_client.post(
        f"/api/v1/ingestion/batches/{b_body['id']}/retry",
        headers=_auth(tok),
    )
    assert r_retry.status_code == 200
    assert r_retry.json()["loaded_rows"] == 3

    # XLSX upload with 1 dup + 1 new ticket
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(
        [
            "external_ticket_id",
            "external_customer_id",
            "subject",
            "status",
            "priority",
            "channel",
            "opened_at",
            "resolved_at",
        ]
    )
    ws.append(["ZD-1", "EXT-T1", "Dup ZD1", "open", "low", "email", "2026-06-01T10:00:00Z", ""])
    ws.append(["ZD-4", "EXT-T1", "New XLSX", "open", "high", "web", "2026-06-03T10:00:00Z", ""])
    buf = io.BytesIO()
    wb.save(buf)
    r_xlsx = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "support_tickets"},
        files={
            "file": (
                "tickets.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r_xlsx.status_code == 201, r_xlsx.text
    assert r_xlsx.json()["loaded_rows"] == 1
    assert r_xlsx.json()["duplicate_rows"] == 1


@pytest.mark.integration
def test_support_tickets_rls_append_only_events_and_composite_fks(
    live_api_client: TestClient,
    admin_engine: Engine,
    db_engine: Engine,
) -> None:
    slug_a = f"tkt-rls-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"tkt-rls-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="trls-a@example.com", slug=slug_a, name="TRLS A")
    org_b = _register_org(live_api_client, email="trls-b@example.com", slug=slug_b, name="TRLS B")
    oid_a = uuid.UUID(str(org_a["active_organization"]["id"]))
    oid_b = uuid.UUID(str(org_b["active_organization"]["id"]))
    tok_a = str(org_a["access_token"])
    cid_a = _create_customer(live_api_client, tok_a, "RLS Ticket Cust", "rls-tc@example.com")

    t_resp = live_api_client.post(
        "/api/v1/support-tickets",
        headers=_auth(tok_a),
        json={"customer_id": cid_a, "subject": "RLS test ticket"},
    )
    assert t_resp.status_code == 201
    tid_a = uuid.UUID(str(t_resp.json()["id"]))

    # Direct restricted runtime role (`customer360_app`):
    # 1. Cross-tenant SELECT yields 0 rows on both tables
    for table in ("support_tickets", "support_ticket_events"):
        with db_engine.connect() as conn:
            conn.execute(
                text("SELECT set_config('app.current_org_id', :oid, true)"),
                {"oid": str(oid_b)},
            )
            assert conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
            conn.rollback()

    # 2. Cross-tenant INSERT rejected by RLS WITH CHECK
    with db_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(oid_b)},
        )
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO support_tickets (organization_id, customer_id, ticket_number, "
                    "subject) VALUES (:oid_a, :cid_a, 'SUP-999999', 'Injected')"
                ),
                {"oid_a": oid_a, "cid_a": uuid.UUID(cid_a)},
            )
        conn.rollback()

    # 3. Runtime role cannot DELETE either table or UPDATE support_ticket_events
    with db_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(oid_a)},
        )
        with pytest.raises((ProgrammingError, DBAPIError)):
            conn.execute(text("DELETE FROM support_tickets"))
        conn.rollback()

    with db_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(oid_a)},
        )
        with pytest.raises((ProgrammingError, DBAPIError)):
            conn.execute(text("DELETE FROM support_ticket_events"))
        conn.rollback()

    with db_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(oid_a)},
        )
        with pytest.raises((ProgrammingError, DBAPIError)):
            conn.execute(text("UPDATE support_ticket_events SET event_type = 'closed'"))
        conn.rollback()

    # 4. Composite FK rejects cross-org support_ticket_events and interactions.support_ticket_id
    with admin_engine.connect() as conn:
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO support_ticket_events (organization_id, support_ticket_id, "
                    "event_type) VALUES (:oid_b, :tid_a, 'updated')"
                ),
                {"oid_b": oid_b, "tid_a": tid_a},
            )
        conn.rollback()

    with admin_engine.connect() as conn:
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO interactions (organization_id, customer_id, interaction_type, "
                    "support_ticket_id, occurred_at) "
                    "VALUES (:oid_a, :cid_a, 'call', :tid_fake, :now)"
                ),
                {
                    "oid_a": oid_a,
                    "cid_a": uuid.UUID(cid_a),
                    "tid_fake": uuid.uuid4(),
                    "now": datetime.now(tz=UTC) + timedelta(minutes=1),
                },
            )
        conn.rollback()
