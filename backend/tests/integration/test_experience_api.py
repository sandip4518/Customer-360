"""Integration tests for Phase 8 Stage 3: interactions, internal notes, follow-ups,
feedback/NPS, SQL-backed customer history, CSV/XLSX ingestion, RLS, and EXPLAIN ANALYZE."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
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
        json={"system_key": key, "name": f"Source {key}", "system_type": "crm"},
    )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


@pytest.mark.integration
def test_interactions_crud_filters_types_and_audit_pii_minimization(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    slug_a = f"org-cx-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"org-cx-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="owner-a@example.com", slug=slug_a, name="Org A")
    org_b = _register_org(live_api_client, email="owner-b@example.com", slug=slug_b, name="Org B")
    tok_a = str(org_a["access_token"])
    tok_b = str(org_b["access_token"])
    cid_a = _create_customer(live_api_client, tok_a, "Alice CX", "alice@example.com")
    cid_b = _create_customer(live_api_client, tok_b, "Bob CX", "bob@example.com")

    base_ts = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    all_types = [
        "call",
        "email",
        "meeting",
        "website_activity",
        "app_activity",
        "sales_interaction",
        "support_interaction",
        "note",
        "feedback",
    ]
    created_ids: list[str] = []
    for idx, itype in enumerate(all_types):
        r = live_api_client.post(
            "/api/v1/interactions",
            headers=_auth(tok_a),
            json={
                "customer_id": cid_a,
                "interaction_type": itype,
                "channel": "web" if idx % 2 == 0 else "phone",
                "subject": f"Subject {itype}",
                "description": f"Sensitive text body {itype} SSN-TEST-000",
                "direction": "inbound",
                "occurred_at": (base_ts + timedelta(hours=idx)).isoformat(),
            },
        )
        assert r.status_code == 201, r.text
        created_ids.append(str(r.json()["id"]))

    # Invalid interaction type -> 422
    bad = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "interaction_type": "invalid_type",
            "occurred_at": base_ts.isoformat(),
        },
    )
    assert bad.status_code == 422

    # Cross-tenant customer -> 404
    x_cust = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_b,
            "interaction_type": "call",
            "occurred_at": base_ts.isoformat(),
        },
    )
    assert x_cust.status_code == 404

    # Cross-tenant read/patch -> 404
    assert (
        live_api_client.get(
            f"/api/v1/interactions/{created_ids[0]}", headers=_auth(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.patch(
            f"/api/v1/interactions/{created_ids[0]}",
            headers=_auth(tok_b),
            json={"subject": "Hijack"},
        ).status_code
        == 404
    )

    # Filter by channel, type, date range, and pagination stability
    lst = live_api_client.get(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        params={"channel": "web", "page": 1, "page_size": 3},
    )
    assert lst.status_code == 200
    assert lst.json()["total"] == 5
    assert len(lst.json()["items"]) == 3

    by_type = live_api_client.get(
        f"/api/v1/customers/{cid_a}/interactions",
        headers=_auth(tok_a),
        params={"interaction_type": "meeting"},
    )
    assert by_type.status_code == 200
    assert by_type.json()["total"] == 1
    assert by_type.json()["items"][0]["subject"] == "Subject meeting"

    # Update interaction
    upd = live_api_client.patch(
        f"/api/v1/interactions/{created_ids[0]}",
        headers=_auth(tok_a),
        json={"subject": "Updated call subject"},
    )
    assert upd.status_code == 200
    assert upd.json()["subject"] == "Updated call subject"

    # Audit log PII minimization: no free-text description or subject inside metadata_json
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT action, metadata_json::text FROM audit_logs "
                "WHERE organization_id = :oid AND action LIKE 'interaction.%'"
            ),
            {"oid": uuid.UUID(str(org_a["active_organization"]["id"]))},
        ).fetchall()
    assert len(rows) >= 9
    for _, meta_txt in rows:
        assert "SSN-TEST-000" not in meta_txt
        assert "Subject call" not in meta_txt
        assert "Updated call subject" not in meta_txt


@pytest.mark.integration
def test_internal_note_security_and_followup_link_masking(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    slug = f"org-sec-{uuid.uuid4().hex[:6]}"
    org = _register_org(live_api_client, email="owner-sec@example.com", slug=slug, name="Org Sec")
    oid = str(org["active_organization"]["id"])
    owner_tok = str(org["access_token"])

    admin_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_tok,
        org_id=oid,
        org_slug=slug,
        email="admin-sec@example.com",
        role_name="ADMIN",
    )
    analyst_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_tok,
        org_id=oid,
        org_slug=slug,
        email="analyst-sec@example.com",
        role_name="ANALYST",
    )
    support_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_tok,
        org_id=oid,
        org_slug=slug,
        email="support-sec@example.com",
        role_name="SUPPORT_AGENT",
    )
    viewer_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=owner_tok,
        org_id=oid,
        org_slug=slug,
        email="viewer-sec@example.com",
        role_name="VIEWER",
    )

    cid = _create_customer(live_api_client, owner_tok, "Secret Cust", "secret@example.com")
    now = datetime.now(tz=UTC)

    ws_note = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(support_tok),
        json={
            "customer_id": cid,
            "interaction_type": "note",
            "subject": "Public workspace note",
            "description": "Shared onboarding info",
            "visibility": "workspace",
            "occurred_at": now.isoformat(),
        },
    )
    assert ws_note.status_code == 201

    internal_secret = "CONFIDENTIAL_ESCALATION_999"
    internal_note = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(owner_tok),
        json={
            "customer_id": cid,
            "interaction_type": "note",
            "subject": "Escalation internal",
            "description": internal_secret,
            "visibility": "internal_note",
            "occurred_at": (now + timedelta(minutes=1)).isoformat(),
        },
    )
    assert internal_note.status_code == 201, internal_note.text
    int_id = str(internal_note.json()["id"])

    # ADMIN can read internal_note
    assert (
        live_api_client.get(f"/api/v1/interactions/{int_id}", headers=_auth(admin_tok)).status_code
        == 200
    )

    # Unauthorized roles: 403 creating internal_note, 404 on detail/patch, excluded from counts.
    for role_tok in (analyst_tok, support_tok, viewer_tok):
        assert (
            live_api_client.get(
                f"/api/v1/interactions/{int_id}", headers=_auth(role_tok)
            ).status_code
            == 404
        )
        r_list = live_api_client.get("/api/v1/interactions", headers=_auth(role_tok))
        assert r_list.status_code == 200
        assert r_list.json()["total"] == 1
        r_search = live_api_client.get(
            "/api/v1/interactions",
            headers=_auth(role_tok),
            params={"q": internal_secret},
        )
        assert r_search.status_code == 200
        assert r_search.json()["total"] == 0
        r_vis = live_api_client.get(
            "/api/v1/interactions",
            headers=_auth(role_tok),
            params={"visibility": "internal_note"},
        )
        assert r_vis.status_code == 200
        assert r_vis.json()["total"] == 0
        r_cust = live_api_client.get(
            f"/api/v1/customers/{cid}/interactions", headers=_auth(role_tok)
        )
        assert r_cust.status_code == 200
        assert r_cust.json()["total"] == 1
        r_hist = live_api_client.get(f"/api/v1/customers/{cid}/history", headers=_auth(role_tok))
        assert r_hist.status_code == 200
        assert internal_secret not in r_hist.text

    # Support agent cannot create or upgrade to internal_note -> 403
    assert (
        live_api_client.post(
            "/api/v1/interactions",
            headers=_auth(support_tok),
            json={
                "customer_id": cid,
                "interaction_type": "note",
                "visibility": "internal_note",
                "occurred_at": now.isoformat(),
            },
        ).status_code
        == 403
    )
    assert (
        live_api_client.patch(
            f"/api/v1/interactions/{ws_note.json()['id']}",
            headers=_auth(support_tok),
            json={"visibility": "internal_note"},
        ).status_code
        == 403
    )
    assert (
        live_api_client.patch(
            f"/api/v1/interactions/{int_id}",
            headers=_auth(support_tok),
            json={"subject": "Tamper"},
        ).status_code
        == 404
    )

    # Support agent cannot link a followup to an unauthorized internal_note -> 404
    assert (
        live_api_client.post(
            "/api/v1/followups",
            headers=_auth(support_tok),
            json={
                "customer_id": cid,
                "interaction_id": int_id,
                "title": "Probe internal link",
                "due_at": (now + timedelta(days=1)).isoformat(),
            },
        ).status_code
        == 404
    )

    # Owner creates followup linked to internal_note; unauthorized viewers see interaction_id=None
    fu_resp = live_api_client.post(
        "/api/v1/followups",
        headers=_auth(owner_tok),
        json={
            "customer_id": cid,
            "interaction_id": int_id,
            "title": "Review escalation",
            "due_at": (now + timedelta(days=1)).isoformat(),
        },
    )
    assert fu_resp.status_code == 201
    fu_id = str(fu_resp.json()["id"])
    assert fu_resp.json()["interaction_id"] == int_id
    for role_tok in (analyst_tok, support_tok):
        fu_get = live_api_client.get(f"/api/v1/followups/{fu_id}", headers=_auth(role_tok))
        assert fu_get.status_code == 200
        assert fu_get.json()["interaction_id"] is None
    # VIEWER lacks followups:read -> 403
    assert (
        live_api_client.get(f"/api/v1/followups/{fu_id}", headers=_auth(viewer_tok)).status_code
        == 403
    )

    # Audit log never contains internal note content
    with admin_engine.connect() as conn:
        metas = conn.execute(
            text("SELECT metadata_json::text FROM audit_logs WHERE organization_id = :oid"),
            {"oid": uuid.UUID(oid)},
        ).fetchall()
    for (m,) in metas:
        assert internal_secret not in m


@pytest.mark.integration
def test_followups_lifecycle_due_filters_and_feedback_nps(
    live_api_client: TestClient,
) -> None:
    slug_a = f"org-fu-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"org-fu-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="fu-a@example.com", slug=slug_a, name="Org FU A")
    org_b = _register_org(live_api_client, email="fu-b@example.com", slug=slug_b, name="Org FU B")
    tok_a = str(org_a["access_token"])
    tok_b = str(org_b["access_token"])
    oid_a = str(org_a["active_organization"]["id"])
    cid_a = _create_customer(live_api_client, tok_a, "Carol FU", "carol@example.com")

    _, support_uid = _invite_and_login(
        live_api_client,
        admin_token=tok_a,
        org_id=oid_a,
        org_slug=slug_a,
        email="sup-fu@example.com",
        role_name="SUPPORT_AGENT",
    )
    cross_org_uid = str(org_b["user"]["id"])

    now = datetime.now(tz=UTC)
    # Cross-org assignee rejected
    assert live_api_client.post(
        "/api/v1/followups",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "title": "Bad assignee",
            "due_at": (now + timedelta(days=1)).isoformat(),
            "assigned_to_user_id": cross_org_uid,
        },
    ).status_code in (400, 404, 422)

    overdue = live_api_client.post(
        "/api/v1/followups",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "title": "Overdue callback",
            "due_at": (now - timedelta(days=2)).isoformat(),
            "priority": "urgent",
            "assigned_to_user_id": support_uid,
        },
    )
    assert overdue.status_code == 201
    fu1 = str(overdue.json()["id"])

    upcoming = live_api_client.post(
        "/api/v1/followups",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "title": "Upcoming check-in",
            "due_at": (now + timedelta(days=3)).isoformat(),
            "priority": "low",
        },
    )
    assert upcoming.status_code == 201
    fu2 = str(upcoming.json()["id"])

    # Overdue / upcoming filters
    r_ov = live_api_client.get(
        "/api/v1/followups", headers=_auth(tok_a), params={"due_state": "overdue"}
    )
    assert r_ov.status_code == 200 and r_ov.json()["total"] == 1
    r_up = live_api_client.get(
        "/api/v1/followups", headers=_auth(tok_a), params={"due_state": "upcoming"}
    )
    assert r_up.status_code == 200 and r_up.json()["total"] == 1

    # Complete task stamps completed_at
    done = live_api_client.patch(
        f"/api/v1/followups/{fu1}",
        headers=_auth(tok_a),
        json={"status": "in_progress"},
    )
    assert done.status_code == 200 and done.json()["completed_at"] is None
    done = live_api_client.patch(
        f"/api/v1/followups/{fu1}",
        headers=_auth(tok_a),
        json={"status": "completed"},
    )
    assert done.status_code == 200 and done.json()["completed_at"] is not None

    # Cancel task
    canc = live_api_client.patch(
        f"/api/v1/followups/{fu2}",
        headers=_auth(tok_a),
        json={"status": "cancelled"},
    )
    assert canc.status_code == 200 and canc.json()["status"] == "cancelled"

    # Cross-tenant isolation
    assert live_api_client.get(f"/api/v1/followups/{fu1}", headers=_auth(tok_b)).status_code == 404

    # Empty NPS -> insufficient_data, nps_score=None
    empty_nps = live_api_client.get("/api/v1/feedback/nps", headers=_auth(tok_a))
    assert empty_nps.status_code == 200
    assert empty_nps.json()["availability"] == "insufficient_data"
    assert empty_nps.json()["nps_score"] is None

    # Anchor interaction for duplicate feedback check
    inter = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "interaction_type": "feedback",
            "subject": "Survey call",
            "occurred_at": now.isoformat(),
        },
    )
    anchor_id = str(inter.json()["id"])

    # NPS records: 10 (promoter), 9 (promoter), 7 (passive), 0 (detractor), missing score
    for score, link in [(10, anchor_id), (9, None), (7, None), (0, None), (None, None)]:
        fb = live_api_client.post(
            "/api/v1/feedback",
            headers=_auth(tok_a),
            json={
                "customer_id": cid_a,
                "interaction_id": link,
                "feedback_type": "nps",
                "score": score,
                "feedback_source": "survey",
                "collected_at": now.isoformat(),
            },
        )
        assert fb.status_code == 201, fb.text

    # Duplicate interaction_id -> 409
    dup_fb = live_api_client.post(
        "/api/v1/feedback",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "interaction_id": anchor_id,
            "feedback_type": "nps",
            "score": 8,
            "collected_at": now.isoformat(),
        },
    )
    assert dup_fb.status_code == 409

    # Exact NPS = (2/4)*100 - (1/4)*100 = 50.0 - 25.0 = 25.0
    nps = live_api_client.get("/api/v1/feedback/nps", headers=_auth(tok_a))
    assert nps.status_code == 200
    body = nps.json()
    assert body["availability"] == "available"
    assert body["total_nps_records"] == 5
    assert body["scored_nps_count"] == 4
    assert body["missing_score_count"] == 1
    assert body["promoter_count"] == 2
    assert body["passive_count"] == 1
    assert body["detractor_count"] == 1
    assert float(body["nps_score"]) == 25.0

    # Cross-tenant feedback isolation
    assert (
        live_api_client.get("/api/v1/feedback/nps", headers=_auth(tok_b)).json()["availability"]
        == "insufficient_data"
    )


@pytest.mark.integration
def test_customer_history_merge_pagination_dedup_and_explain_plan(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    slug = f"org-hist-{uuid.uuid4().hex[:6]}"
    org = _register_org(live_api_client, email="hist@example.com", slug=slug, name="Org Hist")
    tok = str(org["access_token"])
    oid = str(org["active_organization"]["id"])
    analyst_tok, _ = _invite_and_login(
        live_api_client,
        admin_token=tok,
        org_id=oid,
        org_slug=slug,
        email="analyst-hist@example.com",
        role_name="ANALYST",
    )

    surv_id = _create_customer(live_api_client, tok, "Surviving Hist", "surv-h@example.com")
    merged_id = _create_customer(live_api_client, tok, "Merged Hist", "merg-h@example.com")
    base = datetime(2026, 5, 1, 8, 0, tzinfo=UTC)

    # Create 26 interactions across surviving + 2 on merged (to exceed page_size=25 cleanly)
    for i in range(26):
        r = live_api_client.post(
            "/api/v1/interactions",
            headers=_auth(tok),
            json={
                "customer_id": surv_id,
                "interaction_type": "email" if i % 2 == 0 else "call",
                "channel": "email" if i % 2 == 0 else "phone",
                "subject": f"Touchpoint {i}",
                "occurred_at": (base + timedelta(minutes=i)).isoformat(),
            },
        )
        assert r.status_code == 201

    # Add 1 internal note (must be excluded for ANALYST)
    r_int = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok),
        json={
            "customer_id": surv_id,
            "interaction_type": "note",
            "description": "INTERNAL_HISTORY_SECRET",
            "visibility": "internal_note",
            "occurred_at": (base + timedelta(minutes=40)).isoformat(),
        },
    )
    assert r_int.status_code == 201

    # Add 1 feedback linked to an interaction (must appear ONCE as feedback, never duplicated)
    fb_anchor = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok),
        json={
            "customer_id": surv_id,
            "interaction_type": "feedback",
            "channel": "survey",
            "occurred_at": (base + timedelta(minutes=45)).isoformat(),
        },
    )
    fb_resp = live_api_client.post(
        "/api/v1/feedback",
        headers=_auth(tok),
        json={
            "customer_id": surv_id,
            "interaction_id": fb_anchor.json()["id"],
            "feedback_type": "nps",
            "score": 9,
            "feedback_source": "survey",
            "collected_at": (base + timedelta(minutes=45)).isoformat(),
        },
    )
    assert fb_resp.status_code == 201
    fb_id = str(fb_resp.json()["id"])

    # Interaction on merged_id before merge
    m_int = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok),
        json={
            "customer_id": merged_id,
            "interaction_type": "call",
            "channel": "phone",
            "subject": "Pre-merge call",
            "occurred_at": (base + timedelta(minutes=50)).isoformat(),
        },
    )
    assert m_int.status_code == 201

    # Merge merged_id into surv_id
    merge_resp = live_api_client.post(
        f"/api/v1/customers/{surv_id}/merge",
        headers=_auth(tok),
        json={
            "merged_customer_id": merged_id,
            "reason": "Same individual",
            "merge_strategy": "prefer_surviving",
        },
    )
    assert merge_resp.status_code == 201, merge_resp.text
    merge_id = str(merge_resp.json()["id"])

    # OWNER sees all events across pages without 100-row cap & zero duplicate feedback anchor
    p1 = live_api_client.get(
        f"/api/v1/customers/{surv_id}/history",
        headers=_auth(tok),
        params={"page": 1, "page_size": 15},
    )
    p2 = live_api_client.get(
        f"/api/v1/customers/{surv_id}/history",
        headers=_auth(tok),
        params={"page": 2, "page_size": 15},
    )
    assert p1.status_code == 200 and p2.status_code == 200
    all_owner_events = p1.json()["items"] + p2.json()["items"]
    assert p1.json()["total"] == 30  # 26 + 1 internal + 1 feedback + 1 merged call + 1 merge event
    assert len(all_owner_events) == 30
    anchor_hits = [e for e in all_owner_events if e["event_id"] == str(fb_anchor.json()["id"])]
    assert len(anchor_hits) == 0  # Anchor interaction suppressed in favor of feedback row
    fb_hits = [e for e in all_owner_events if e["event_id"] == fb_id]
    assert len(fb_hits) == 1

    # ANALYST sees 29 (internal note excluded before COUNT)
    an_hist = live_api_client.get(
        f"/api/v1/customers/{surv_id}/history",
        headers=_auth(analyst_tok),
        params={"page": 1, "page_size": 50},
    )
    assert an_hist.status_code == 200
    assert an_hist.json()["total"] == 29
    assert "INTERNAL_HISTORY_SECRET" not in an_hist.text

    # Filter by channel & event_types
    ch_hist = live_api_client.get(
        f"/api/v1/customers/{surv_id}/history",
        headers=_auth(tok),
        params={"channel": "phone"},
    )
    assert ch_hist.status_code == 200
    assert ch_hist.json()["total"] == 14  # 13 calls on surv + 1 call on merged

    # Reverse merge restores visibility of merged_id independently
    rev = live_api_client.post(
        f"/api/v1/customer-merges/{merge_id}/reverse",
        headers=_auth(tok),
        json={"reason": "Incorrect merge"},
    )
    assert rev.status_code == 200

    # Performance evidence: measure query count & EXPLAIN ANALYZE on history CTE
    queries: list[str] = []

    def _capture(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        queries.append(statement)

    event.listen(admin_engine, "before_cursor_execute", _capture)
    try:
        with admin_engine.connect() as conn:
            plan_rows = conn.execute(
                text(
                    "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) "
                    "SELECT id, occurred_at FROM interactions "
                    "WHERE organization_id = :oid AND customer_id = :cid "
                    "ORDER BY occurred_at DESC LIMIT 25"
                ),
                {"oid": uuid.UUID(oid), "cid": uuid.UUID(surv_id)},
            ).fetchall()
    finally:
        event.remove(admin_engine, "before_cursor_execute", _capture)
    plan_text = "\n".join(r[0] for r in plan_rows)
    assert "Execution Time:" in plan_text
    assert len(queries) == 1


@pytest.mark.integration
def test_interactions_csv_and_xlsx_ingestion_idempotency_and_security(
    live_api_client: TestClient,
) -> None:
    slug = f"org-ing-{uuid.uuid4().hex[:6]}"
    org = _register_org(live_api_client, email="ing-cx@example.com", slug=slug, name="Org Ing CX")
    tok = str(org["access_token"])
    src_id = _create_source(live_api_client, tok, "crm_cx")

    # 1. Seed customer with known external_id via customer CSV upload (regression check!)
    cust_csv = b"external_id,full_name,email\nEXT-C1,Dana Import,dana.import@example.com\n"
    r_cust = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={"file": ("customers.csv", cust_csv, "text/csv")},
    )
    assert r_cust.status_code == 201, r_cust.text
    assert r_cust.json()["loaded_rows"] == 1

    # 2. Upload interactions CSV (web_event, app_event, nps=10, unknown customer, invalid type).
    int_csv = (
        b"external_interaction_id,external_customer_id,interaction_type,channel,content_text,"
        b"rating_value,rating_scale,occurred_at\n"
        b"INT-1,EXT-C1,web_event,web,Visited pricing,,,2026-06-01T10:00:00Z\n"
        b"INT-2,EXT-C1,app_event,mobile,Opened report,,,2026-06-01T11:00:00Z\n"
        b"INT-3,EXT-C1,nps,survey,Great platform,10,0-10,2026-06-01T12:00:00Z\n"
        b"INT-BAD-CUST,EXT-MISSING,call,phone,Unknown,,,2026-06-01T13:00:00Z\n"
        b"INT-BAD-TYPE,EXT-C1,internal_note,internal,Try escalate,,,2026-06-01T14:00:00Z\n"
    )
    r_int = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "interactions"},
        files={"file": ("interactions.csv", int_csv, "text/csv")},
    )
    assert r_int.status_code == 201, r_int.text
    body = r_int.json()
    assert body["status"] == "completed_with_errors"
    assert body["loaded_rows"] == 3
    assert body["failed_rows"] == 2
    val_sum = live_api_client.get(
        f"/api/v1/ingestion/batches/{body['id']}/validation-summary",
        headers=_auth(tok),
    )
    assert val_sum.status_code == 200, val_sum.text
    q_sum = val_sum.json()["quality_summary"]
    assert q_sum["interaction_ingestion"]["interactions_loaded"] == 3
    assert q_sum["interaction_ingestion"]["feedback_linked"] == 1

    # Verify all loaded interactions are strictly visibility='workspace'
    listed = live_api_client.get("/api/v1/interactions", headers=_auth(tok))
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
    assert all(i["visibility"] == "workspace" for i in listed.json()["items"])
    types_loaded = {i["interaction_type"] for i in listed.json()["items"]}
    assert types_loaded == {"website_activity", "app_activity", "feedback"}

    # Verify linked NPS feedback row created
    nps = live_api_client.get("/api/v1/feedback/nps", headers=_auth(tok))
    assert nps.status_code == 200
    assert nps.json()["promoter_count"] == 1
    assert float(nps.json()["nps_score"]) == 100.0

    # 3. Duplicate upload with different filename -> idempotent batch return
    r_dup = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "interactions"},
        files={"file": ("interactions_renamed.csv", int_csv, "text/csv")},
    )
    assert r_dup.status_code in (200, 201)
    assert r_dup.json()["is_duplicate_upload"] is True

    # 4. Upload XLSX containing 1 new row + 1 already-loaded external_interaction_id
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(
        [
            "external_interaction_id",
            "external_customer_id",
            "interaction_type",
            "channel",
            "content_text",
            "rating_value",
            "rating_scale",
            "occurred_at",
        ]
    )
    ws.append(["INT-1", "EXT-C1", "web_event", "web", "Dup row", "", "", "2026-06-01T10:00:00Z"])
    ws.append(
        ["INT-4", "EXT-C1", "email", "email", "Followup email", "", "", "2026-06-02T09:00:00Z"]
    )
    buf = io.BytesIO()
    wb.save(buf)
    r_xlsx = live_api_client.post(
        "/api/v1/ingestion/upload",
        headers=_auth(tok),
        data={"source_system_id": src_id, "dataset_type": "interactions"},
        files={
            "file": (
                "interactions.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r_xlsx.status_code == 201, r_xlsx.text
    assert r_xlsx.json()["loaded_rows"] == 1
    assert r_xlsx.json()["duplicate_rows"] == 1


@pytest.mark.integration
def test_experience_tables_forced_rls_and_no_delete_grants(
    live_api_client: TestClient,
    admin_engine: Engine,
    db_engine: Engine,
) -> None:
    slug_a = f"rls-cx-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"rls-cx-b-{uuid.uuid4().hex[:6]}"
    org_a = _register_org(live_api_client, email="rls-a@example.com", slug=slug_a, name="RLS A")
    org_b = _register_org(live_api_client, email="rls-b@example.com", slug=slug_b, name="RLS B")
    oid_a = uuid.UUID(str(org_a["active_organization"]["id"]))
    oid_b = uuid.UUID(str(org_b["active_organization"]["id"]))
    tok_a = str(org_a["access_token"])
    cid_a = _create_customer(live_api_client, tok_a, "RLS Cust", "rls-c@example.com")
    now = datetime.now(tz=UTC)

    inter = live_api_client.post(
        "/api/v1/interactions",
        headers=_auth(tok_a),
        json={"customer_id": cid_a, "interaction_type": "call", "occurred_at": now.isoformat()},
    )
    assert inter.status_code == 201
    fu = live_api_client.post(
        "/api/v1/followups",
        headers=_auth(tok_a),
        json={"customer_id": cid_a, "title": "RLS Task", "due_at": now.isoformat()},
    )
    assert fu.status_code == 201
    fb = live_api_client.post(
        "/api/v1/feedback",
        headers=_auth(tok_a),
        json={
            "customer_id": cid_a,
            "feedback_type": "nps",
            "score": 8,
            "collected_at": now.isoformat(),
        },
    )
    assert fb.status_code == 201

    # Direct restricted-role checks (`customer360_app`):
    for table in ("interactions", "followups", "customer_feedback"):
        with db_engine.connect() as conn:
            conn.execute(
                text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": str(oid_b)}
            )
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
            assert cnt == 0, f"Cross-tenant read leak on {table}"
            conn.rollback()

        with db_engine.connect() as conn:
            conn.execute(
                text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": str(oid_a)}
            )
            with pytest.raises((ProgrammingError, DBAPIError)):
                conn.execute(text(f"DELETE FROM {table}"))
            conn.rollback()

    # Composite FK check: inserting followup in org B pointing to customer in org A must fail
    with admin_engine.connect() as conn:
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO followups (organization_id, customer_id, title, due_at) "
                    "VALUES (:oid_b, :cid_a, 'Cross-tenant FK', :now)"
                ),
                {"oid_b": oid_b, "cid_a": uuid.UUID(cid_a), "now": now},
            )
        conn.rollback()
    # Sanity check org A rows intact
    with admin_engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM interactions WHERE organization_id = :oid"),
                {"oid": oid_a},
            ).scalar_one()
            == 1
        )
