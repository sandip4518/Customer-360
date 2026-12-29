"""Integration tests for Phase 8 Stage 5: campaigns lifecycle, frozen audience snapshots,
append-only events, engagement summary, 5-role RBAC, customer history 10th source,
CSV/XLSX ingestion (incl. conflict detection & retry), forced RLS & composite tenant FKs."""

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


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_source(client: TestClient, token: str, key: str = "esp_main") -> str:
    r = client.post(
        "/api/v1/source-systems",
        headers=_hdr(token),
        json={"system_key": key, "name": f"Source {key}", "system_type": "other"},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _upload_csv(
    client: TestClient,
    token: str,
    *,
    source_id: str,
    dataset_type: str,
    filename: str,
    content: str,
    idempotency_key: str | None = None,
) -> Any:
    headers = _hdr(token)
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return client.post(
        "/api/v1/ingestion/upload",
        headers=headers,
        data={"source_system_id": source_id, "dataset_type": dataset_type},
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )


def _create_customer(client: TestClient, token: str, name: str, email: str) -> str:
    r = client.post(
        "/api/v1/customers",
        headers=_hdr(token),
        json={"full_name": name, "primary_email": email},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


@pytest.mark.integration
def test_campaign_crud_lifecycle_and_optimistic_lock(live_api_client: TestClient) -> None:
    org = _register_org(live_api_client, email="c1@example.com", slug="camp-life", name="CampLife")
    tok = org["access_token"]
    now = datetime.now(tz=UTC)

    c1 = live_api_client.post(
        "/api/v1/campaigns",
        headers=_hdr(tok),
        json={
            "name": "Q1 Retention Email",
            "description": "Win back lapsed subscribers",
            "campaign_type": "email",
            "objective": "retention",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(days=14)).isoformat(),
        },
    )
    assert c1.status_code == 201, c1.text
    body1 = c1.json()
    assert body1["campaign_code"] == "CMP-000001"
    assert body1["status"] == "draft"
    assert body1["version"] == 1
    cid = body1["id"]

    c2 = live_api_client.post(
        "/api/v1/campaigns",
        headers=_hdr(tok),
        json={"name": "Q2 SMS Launch", "campaign_type": "sms", "objective": "acquisition"},
    )
    assert c2.status_code == 201
    assert c2.json()["campaign_code"] == "CMP-000002"

    # Generic PATCH forbids status/code/org.
    assert (
        live_api_client.patch(
            f"/api/v1/campaigns/{cid}", headers=_hdr(tok), json={"status": "active"}
        ).status_code
        == 422
    )

    # Metadata update bumps version.
    upd = live_api_client.patch(
        f"/api/v1/campaigns/{cid}",
        headers=_hdr(tok),
        json={"name": "Q1 Retention Email v2", "expected_version": 1},
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2

    # Stale version rejected.
    stale = live_api_client.post(
        f"/api/v1/campaigns/{cid}/activate",
        headers=_hdr(tok),
        json={"expected_version": 1},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    # Invalid transitions rejected.
    assert (
        live_api_client.post(
            f"/api/v1/campaigns/{cid}/pause", headers=_hdr(tok), json={}
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            f"/api/v1/campaigns/{cid}/complete", headers=_hdr(tok), json={}
        ).status_code
        == 409
    )

    # Valid path: draft -> active -> paused -> active -> completed -> archived.
    r = live_api_client.post(f"/api/v1/campaigns/{cid}/activate", headers=_hdr(tok), json={})
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert r.json()["activated_at"] is not None

    r = live_api_client.post(
        f"/api/v1/campaigns/{cid}/pause", headers=_hdr(tok), json={"reason": "QA"}
    )
    assert r.status_code == 200 and r.json()["status"] == "paused"

    r = live_api_client.post(f"/api/v1/campaigns/{cid}/resume", headers=_hdr(tok), json={})
    assert r.status_code == 200 and r.json()["status"] == "active"

    r = live_api_client.post(f"/api/v1/campaigns/{cid}/complete", headers=_hdr(tok), json={})
    assert r.status_code == 200 and r.json()["status"] == "completed"

    # Completed blocks metadata edits and audience snapshot changes.
    assert (
        live_api_client.patch(
            f"/api/v1/campaigns/{cid}", headers=_hdr(tok), json={"name": "Nope"}
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            f"/api/v1/campaigns/{cid}/audience/snapshot",
            headers=_hdr(tok),
            json={"source_type": "static_list", "customer_ids": [str(uuid.uuid4())]},
        ).status_code
        == 409
    )

    r = live_api_client.post(f"/api/v1/campaigns/{cid}/archive", headers=_hdr(tok), json={})
    assert r.status_code == 200 and r.json()["status"] == "archived"

    # Archived is terminal and blocks events.
    assert (
        live_api_client.post(
            f"/api/v1/campaigns/{cid}/activate", headers=_hdr(tok), json={}
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            f"/api/v1/campaigns/{cid}/events",
            headers=_hdr(tok),
            json={"event_type": "sent", "occurred_at": now.isoformat()},
        ).status_code
        == 409
    )


@pytest.mark.integration
def test_frozen_audience_snapshot_survives_segment_refresh_and_merges(
    live_api_client: TestClient,
) -> None:
    org = _register_org(live_api_client, email="aud@example.com", slug="camp-aud", name="CampAud")
    tok = org["access_token"]

    cust_a = _create_customer(live_api_client, tok, "Alice A", "alice.a@example.com")
    cust_b = _create_customer(live_api_client, tok, "Bob B", "bob.b@example.com")
    cust_c = _create_customer(live_api_client, tok, "Cara C", "cara.c@example.com")

    # Create static segment v1 with A and B.
    seg = live_api_client.post(
        "/api/v1/segments",
        headers=_hdr(tok),
        json={
            "segment_key": "vip_static",
            "segment_type": "static",
            "display_name": "VIP Static",
            "initial_customer_ids": [cust_a, cust_b],
        },
    )
    assert seg.status_code == 201, seg.text
    seg_v1_id = seg.json()["id"]

    camp = live_api_client.post(
        "/api/v1/campaigns",
        headers=_hdr(tok),
        json={"name": "VIP Freeze Test", "target_segment_id": seg_v1_id},
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]

    # Freeze audience snapshot v1 from segment v1.
    snap1 = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/audience/snapshot",
        headers=_hdr(tok),
        json={"source_type": "segment_snapshot", "source_segment_id": seg_v1_id},
    )
    assert snap1.status_code == 200, snap1.text
    assert snap1.json()["snapshot_version"] == 1
    assert snap1.json()["member_count"] == 2

    # Mutate live segment: remove B, add C, refresh -> segment v2.
    live_api_client.delete(f"/api/v1/segments/{seg_v1_id}/members/{cust_b}", headers=_hdr(tok))
    live_api_client.post(
        f"/api/v1/segments/{seg_v1_id}/members", headers=_hdr(tok), json={"customer_ids": [cust_c]}
    )
    ref = live_api_client.post(f"/api/v1/segments/{seg_v1_id}/refresh", headers=_hdr(tok), json={})
    assert ref.status_code == 200, ref.text
    seg_v2_id = ref.json()["segment"]["id"]
    assert seg_v2_id != seg_v1_id

    # Campaign audience snapshot v1 MUST STILL contain {A, B}, NOT C!
    aud1 = live_api_client.get(f"/api/v1/campaigns/{camp_id}/audience", headers=_hdr(tok))
    assert aud1.status_code == 200
    assert {m["customer_id"] for m in aud1.json()["items"]} == {cust_a, cust_b}

    # Merge B into A, then snapshot static_list [A, B, C] -> dedups merged B into A -> {A, C}.
    m_resp = live_api_client.post(
        f"/api/v1/customers/{cust_a}/merge",
        headers=_hdr(tok),
        json={"merged_customer_id": cust_b, "merge_strategy": "prefer_surviving", "reason": "dup"},
    )
    assert m_resp.status_code == 201, m_resp.text

    snap2 = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/audience/snapshot",
        headers=_hdr(tok),
        json={"source_type": "static_list", "customer_ids": [cust_a, cust_b, cust_c]},
    )
    assert snap2.status_code == 200, snap2.text
    assert snap2.json()["snapshot_version"] == 2
    assert snap2.json()["member_count"] == 2
    assert snap2.json()["deduplicated_count"] == 1

    # Current snapshot v2 = {A, C}; historical snapshot v1 STILL queryable = {A, B}.
    aud2 = live_api_client.get(f"/api/v1/campaigns/{camp_id}/audience", headers=_hdr(tok))
    assert {m["customer_id"] for m in aud2.json()["items"]} == {cust_a, cust_c}
    aud1_hist = live_api_client.get(
        f"/api/v1/campaigns/{camp_id}/audience?snapshot_version=1", headers=_hdr(tok)
    )
    assert {m["customer_id"] for m in aud1_hist.json()["items"]} == {cust_a, cust_b}


@pytest.mark.integration
def test_events_summary_history_and_rbac_matrix(live_api_client: TestClient) -> None:
    org_a = _register_org(live_api_client, email="ownera@example.com", slug="cmp-orga", name="OrgA")
    org_b = _register_org(live_api_client, email="ownerb@example.com", slug="cmp-orgb", name="OrgB")
    tok_owner = org_a["access_token"]
    tok_b = org_b["access_token"]
    oid_a = org_a["active_organization"]["id"]

    tok_admin, _ = _invite_and_login(
        live_api_client,
        admin_token=tok_owner,
        org_id=oid_a,
        org_slug="cmp-orga",
        email="admina@example.com",
        role_name="ADMIN",
    )
    tok_analyst, _ = _invite_and_login(
        live_api_client,
        admin_token=tok_owner,
        org_id=oid_a,
        org_slug="cmp-orga",
        email="analysta@example.com",
        role_name="ANALYST",
    )
    tok_agent, _ = _invite_and_login(
        live_api_client,
        admin_token=tok_owner,
        org_id=oid_a,
        org_slug="cmp-orga",
        email="agenta@example.com",
        role_name="SUPPORT_AGENT",
    )
    tok_viewer, _ = _invite_and_login(
        live_api_client,
        admin_token=tok_owner,
        org_id=oid_a,
        org_slug="cmp-orga",
        email="viewera@example.com",
        role_name="VIEWER",
    )

    cust = _create_customer(live_api_client, tok_owner, "Dana D", "dana@example.com")
    camp = live_api_client.post(
        "/api/v1/campaigns",
        headers=_hdr(tok_admin),
        json={"name": "RBAC Campaign", "campaign_type": "email", "objective": "activation"},
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]

    # Empty summary reports insufficient_data truthfully.
    s0 = live_api_client.get(f"/api/v1/campaigns/{camp_id}/summary", headers=_hdr(tok_owner))
    assert s0.status_code == 200
    assert s0.json()["availability"] == "insufficient_data"
    assert s0.json()["total_events"] == 0

    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    # Two clicks by the same customer -> event_count=2, unique_customer_count=1.
    e1 = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/events",
        headers=_hdr(tok_owner),
        json={
            "customer_id": cust,
            "event_type": "clicked",
            "occurred_at": t0.isoformat(),
            "external_event_id": "m-evt-1",
        },
    )
    assert e1.status_code == 201, e1.text
    e2 = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/events",
        headers=_hdr(tok_owner),
        json={
            "customer_id": cust,
            "event_type": "clicked",
            "occurred_at": (t0 + timedelta(minutes=5)).isoformat(),
            "external_event_id": "m-evt-2",
        },
    )
    assert e2.status_code == 201

    # Duplicate external_event_id with same payload vs conflicting payload.
    dup = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/events",
        headers=_hdr(tok_owner),
        json={
            "customer_id": cust,
            "event_type": "clicked",
            "occurred_at": t0.isoformat(),
            "external_event_id": "m-evt-1",
        },
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_EXTERNAL_EVENT"
    conf = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/events",
        headers=_hdr(tok_owner),
        json={
            "customer_id": cust,
            "event_type": "converted",
            "occurred_at": t0.isoformat(),
            "external_event_id": "m-evt-1",
        },
    )
    assert conf.status_code == 409 and conf.json()["error"]["code"] == "EVENT_ID_CONFLICT"

    # Unlinked event (customer_id=None).
    e3 = live_api_client.post(
        f"/api/v1/campaigns/{camp_id}/events",
        headers=_hdr(tok_owner),
        json={"event_type": "sent", "occurred_at": t0.isoformat()},
    )
    assert e3.status_code == 201

    # Summary counts distinguish total events vs distinct customers & unresolved events.
    s1 = live_api_client.get(f"/api/v1/campaigns/{camp_id}/summary", headers=_hdr(tok_analyst))
    assert s1.status_code == 200
    assert s1.json()["availability"] == "available"
    assert s1.json()["total_events"] == 3
    assert s1.json()["distinct_customers"] == 1
    assert s1.json()["unresolved_customer_events"] == 1
    clicked_row = next(r for r in s1.json()["breakdown"] if r["event_type"] == "clicked")
    assert clicked_row["event_count"] == 2
    assert clicked_row["unique_customer_count"] == 1

    # 10th customer history source visible to ANALYST/SUPPORT_AGENT, hidden from VIEWER!
    hist_analyst = live_api_client.get(
        f"/api/v1/customers/{cust}/history?event_types=campaign_event", headers=_hdr(tok_analyst)
    )
    assert hist_analyst.status_code == 200
    assert hist_analyst.json()["total"] == 2
    hist_viewer = live_api_client.get(
        f"/api/v1/customers/{cust}/history?event_types=campaign_event", headers=_hdr(tok_viewer)
    )
    assert hist_viewer.status_code == 200
    assert hist_viewer.json()["total"] == 0

    # 5-role RBAC enforcement.
    assert (
        live_api_client.get(f"/api/v1/campaigns/{camp_id}", headers=_hdr(tok_viewer)).status_code
        == 200
    )
    assert (
        live_api_client.get(
            f"/api/v1/campaigns/{camp_id}/events", headers=_hdr(tok_viewer)
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(
            f"/api/v1/campaigns/{camp_id}/summary", headers=_hdr(tok_viewer)
        ).status_code
        == 403
    )
    assert (
        live_api_client.get(
            f"/api/v1/customers/{cust}/campaign-events", headers=_hdr(tok_viewer)
        ).status_code
        == 403
    )
    for denied in (tok_analyst, tok_agent, tok_viewer):
        assert (
            live_api_client.post(
                "/api/v1/campaigns", headers=_hdr(denied), json={"name": "Forbidden Camp"}
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                f"/api/v1/campaigns/{camp_id}/activate", headers=_hdr(denied), json={}
            ).status_code
            == 403
        )
        assert (
            live_api_client.post(
                f"/api/v1/campaigns/{camp_id}/audience/snapshot",
                headers=_hdr(denied),
                json={"source_type": "static_list", "customer_ids": [cust]},
            ).status_code
            == 403
        )

    # Cross-tenant isolation returns 404.
    assert (
        live_api_client.get(f"/api/v1/campaigns/{camp_id}", headers=_hdr(tok_b)).status_code == 404
    )
    assert (
        live_api_client.get(f"/api/v1/campaigns/{camp_id}/events", headers=_hdr(tok_b)).status_code
        == 404
    )


@pytest.mark.integration
def test_campaign_events_csv_xlsx_ingestion_conflict_and_rbac(
    live_api_client: TestClient,
) -> None:
    org = _register_org(live_api_client, email="ing@example.com", slug="cmp-ing", name="CampIng")
    tok = org["access_token"]
    oid = org["active_organization"]["id"]
    src_id = _create_source(live_api_client, tok, key="hubspot_esp")

    tok_agent, _ = _invite_and_login(
        live_api_client,
        admin_token=tok,
        org_id=oid,
        org_slug="cmp-ing",
        email="agenting@example.com",
        role_name="SUPPORT_AGENT",
    )

    # Seed customer through CSV ingestion so external_id is source-scoped.
    cust_csv = "external_id,full_name,email\nC-100,Elena E,elena@example.com\n"
    cu = _upload_csv(
        live_api_client,
        tok,
        source_id=src_id,
        dataset_type="customers",
        filename="c.csv",
        content=cust_csv,
    )
    assert cu.status_code == 201, cu.text

    camp = live_api_client.post(
        "/api/v1/campaigns",
        headers=_hdr(tok),
        json={
            "name": "Ingest Campaign",
            "source_system_id": src_id,
            "source_record_id": "EXT-CMP-1",
        },
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]
    camp_code = camp.json()["campaign_code"]

    # SUPPORT_AGENT lacks campaigns:import (and ingestion:upload) -> 403.
    denied_up = _upload_csv(
        live_api_client,
        tok_agent,
        source_id=src_id,
        dataset_type="campaign_events",
        filename="e.csv",
        content=(
            "external_event_id,external_campaign_id,external_customer_id,event_type,occurred_at\n"
            f"EV-0,{camp_code},C-100,sent,2026-07-01T09:00:00Z\n"
        ),
    )
    assert denied_up.status_code == 403

    # Mixed CSV: 2 valid (by code & source_record_id), 1 unknown campaign, 1 unknown customer.
    ev_csv = (
        "external_event_id,external_campaign_id,external_customer_id,event_type,occurred_at\n"
        f"EV-1,{camp_code},C-100,sent,2026-07-01T09:00:00Z\n"
        "EV-2,EXT-CMP-1,C-100,opened,2026-07-01T09:05:00Z\n"
        "EV-3,MISSING-CAMP,C-100,clicked,2026-07-01T09:10:00Z\n"
        f"EV-4,{camp_code},MISSING-CUST,clicked,2026-07-01T09:15:00Z\n"
    )
    up1 = _upload_csv(
        live_api_client,
        tok,
        source_id=src_id,
        dataset_type="campaign_events",
        filename="events_mixed.csv",
        content=ev_csv,
    )
    assert up1.status_code == 201, up1.text
    b1 = up1.json()
    assert b1["status"] == "completed_with_errors"
    assert b1["loaded_rows"] == 2
    assert b1["failed_rows"] == 2

    vs = live_api_client.get(
        f"/api/v1/ingestion/batches/{b1['id']}/validation-summary", headers=_hdr(tok)
    )
    assert vs.status_code == 200
    assert vs.json()["quality_summary"]["campaign_event_ingestion"]["events_loaded"] == 2

    # Second CSV: EV-1 identical (duplicate), EV-2 conflicting event_type (EVENT_ID_CONFLICT).
    ev_csv2 = (
        "external_event_id,external_campaign_id,external_customer_id,event_type,occurred_at\n"
        f"EV-1,{camp_code},C-100,sent,2026-07-01T09:00:00Z\n"
        "EV-2,EXT-CMP-1,C-100,converted,2026-07-01T09:05:00Z\n"
    )
    up2 = _upload_csv(
        live_api_client,
        tok,
        source_id=src_id,
        dataset_type="campaign_events",
        filename="events_conflict.csv",
        content=ev_csv2,
    )
    assert up2.status_code == 201, up2.text
    b2 = up2.json()
    assert b2["status"] == "completed_with_errors"
    assert b2["duplicate_rows"] == 1
    assert b2["failed_rows"] == 1
    errs2 = live_api_client.get(f"/api/v1/ingestion/batches/{b2['id']}/errors", headers=_hdr(tok))
    err_codes = {e["error_code"] for e in errs2.json()["items"]}
    assert "DUPLICATE_EXTERNAL_EVENT" in err_codes
    assert "EVENT_ID_CONFLICT" in err_codes

    # XLSX upload works seamlessly.
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(
        [
            "external_event_id",
            "external_campaign_id",
            "external_customer_id",
            "event_type",
            "occurred_at",
        ]
    )
    ws.append(["EV-X1", camp_code, "C-100", "converted", "2026-07-02T10:00:00Z"])
    buf = io.BytesIO()
    wb.save(buf)
    up_xlsx = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_hdr(tok),
        data={"source_system_id": src_id, "dataset_type": "campaign_events"},
        files={
            "file": (
                "events.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up_xlsx.status_code == 201, up_xlsx.text
    assert up_xlsx.json()["status"] == "completed"
    assert up_xlsx.json()["loaded_rows"] == 1

    # All 3 persisted events visible on campaign events endpoint.
    ev_list = live_api_client.get(f"/api/v1/campaigns/{camp_id}/events", headers=_hdr(tok))
    assert ev_list.status_code == 200
    assert ev_list.json()["total"] == 3

    # Within-file conflict: EV-W1 opened then EV-W1 clicked in the SAME CSV -> 1 loaded, 1 conflict!
    same_file_csv = (
        "external_event_id,external_campaign_id,external_customer_id,event_type,occurred_at\n"
        f"EV-W1,{camp_code},C-100,opened,2026-07-03T10:00:00Z\n"
        f"EV-W1,{camp_code},C-100,clicked,2026-07-03T10:00:00Z\n"
    )
    up3 = _upload_csv(
        live_api_client,
        tok,
        source_id=src_id,
        dataset_type="campaign_events",
        filename="events_intra_conflict.csv",
        content=same_file_csv,
    )
    assert up3.status_code == 201, up3.text
    assert up3.json()["loaded_rows"] == 1
    assert up3.json()["failed_rows"] == 1
    errs3 = live_api_client.get(
        f"/api/v1/ingestion/batches/{up3.json()['id']}/errors", headers=_hdr(tok)
    )
    assert any(e["error_code"] == "EVENT_ID_CONFLICT" for e in errs3.json()["items"])

    # Safe batch retry on up2 keeps loaded/duplicate counts consistent without inventing rows.
    ret = live_api_client.post(f"/api/v1/ingestion/batches/{b2['id']}/retry", headers=_hdr(tok))
    assert ret.status_code == 200, ret.text
    assert ret.json()["failed_rows"] == 1
    assert ret.json()["duplicate_rows"] == 1


@pytest.mark.integration
def test_direct_rls_least_privilege_and_composite_fks(
    live_api_client: TestClient,
    db_engine: Engine,
) -> None:
    org1 = _register_org(live_api_client, email="rls1@example.com", slug="cmp-rls1", name="RLS1")
    org2 = _register_org(live_api_client, email="rls2@example.com", slug="cmp-rls2", name="RLS2")
    o1 = org1["active_organization"]["id"]
    o2 = org2["active_organization"]["id"]
    t1 = org1["access_token"]
    t2 = org2["access_token"]

    cust1 = _create_customer(live_api_client, t1, "R1 Cust", "r1c@example.com")
    cust2 = _create_customer(live_api_client, t2, "R2 Cust", "r2c@example.com")
    c1 = live_api_client.post(
        "/api/v1/campaigns", headers=_hdr(t1), json={"name": "RLS Camp 1"}
    ).json()["id"]
    live_api_client.post(
        f"/api/v1/campaigns/{c1}/audience/snapshot",
        headers=_hdr(t1),
        json={"source_type": "static_list", "customer_ids": [cust1]},
    )
    ev1 = live_api_client.post(
        f"/api/v1/campaigns/{c1}/events",
        headers=_hdr(t1),
        json={
            "customer_id": cust1,
            "event_type": "sent",
            "occurred_at": datetime.now(tz=UTC).isoformat(),
        },
    ).json()["id"]

    # Cross-tenant reads via restricted runtime role return zero rows.
    with db_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": o2})
        assert conn.execute(text("SELECT COUNT(*) FROM campaigns")).scalar_one() == 0
        assert (
            conn.execute(text("SELECT COUNT(*) FROM campaign_audience_members")).scalar_one() == 0
        )
        assert conn.execute(text("SELECT COUNT(*) FROM campaign_events")).scalar_one() == 0

    # Least-privilege grants: no DELETE on all 3; no UPDATE on append-only campaign_events.
    for stmt in (
        f"DELETE FROM campaigns WHERE id = '{c1}'",
        f"DELETE FROM campaign_audience_members WHERE campaign_id = '{c1}'",
        f"DELETE FROM campaign_events WHERE id = '{ev1}'",
        f"UPDATE campaign_events SET event_type = 'opened' WHERE id = '{ev1}'",
    ):
        with pytest.raises((ProgrammingError, DBAPIError)), db_engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": o1})
            conn.execute(text(stmt))

    # Composite FK blocks cross-tenant customer_id on campaign_events even under org1 RLS context.
    with pytest.raises((ProgrammingError, DBAPIError)), db_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": o1})
        conn.execute(
            text(
                "INSERT INTO campaign_events (organization_id, campaign_id, customer_id, "
                "event_type, occurred_at) VALUES (:oid, :cid, :cust2, 'sent', now())"
            ),
            {"oid": o1, "cid": c1, "cust2": cust2},
        )
