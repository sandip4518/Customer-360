"""Integration & security tests for registration, login, tokens, invitations, RBAC, and audit."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.permissions import RoleName
from app.core.security import verify_password
from app.main import create_app


def _register(
    client: TestClient,
    *,
    email: str,
    slug: str,
    org_name: str = "Acme Corp",
    full_name: str = "Alice Owner",
    password: str = "SecurePass123",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": password,
            "organization_name": org_name,
            "organization_slug": slug,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
def test_register_creates_org_owner_argon2_hash_and_hides_secrets(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    data = _register(live_api_client, email="Owner@Acme.com", slug="acme-corp")
    assert data["user"]["email"] == "owner@acme.com"
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]
    assert data["roles"] == ["OWNER"]
    assert data["active_organization"]["slug"] == "acme-corp"

    with admin_engine.connect() as conn:
        pw_hash = conn.execute(
            text("SELECT password_hash FROM users WHERE email = 'owner@acme.com'")
        ).scalar_one()
        assert pw_hash.startswith("$argon2id$")
        assert pw_hash != "SecurePass123"
        assert verify_password("SecurePass123", pw_hash) is True


@pytest.mark.integration
def test_register_rejects_duplicates_and_role_escalation(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    _register(live_api_client, email="first@acme.com", slug="acme-one")

    # Duplicate email -> 409 and rollback leaves no orphan org.
    dup_email = live_api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "first@acme.com",
            "full_name": "Dup",
            "password": "SecurePass123",
            "organization_name": "Should Rollback",
            "organization_slug": "should-rollback",
        },
    )
    assert dup_email.status_code == 409
    with admin_engine.connect() as conn:
        orphan = conn.execute(
            text("SELECT id FROM organizations WHERE slug = 'should-rollback'")
        ).fetchone()
        assert orphan is None

    # Duplicate slug -> 409 and rollback leaves no orphan user.
    dup_slug = live_api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "second@acme.com",
            "full_name": "Second",
            "password": "SecurePass123",
            "organization_name": "Dup Slug",
            "organization_slug": "acme-one",
        },
    )
    assert dup_slug.status_code == 409
    with admin_engine.connect() as conn:
        orphan_user = conn.execute(
            text("SELECT id FROM users WHERE email = 'second@acme.com'")
        ).fetchone()
        assert orphan_user is None

    # Public registration forbids arbitrary role injection.
    injected = live_api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "hacker@acme.com",
            "full_name": "Hacker",
            "password": "SecurePass123",
            "organization_name": "Bad Org",
            "organization_slug": "bad-org",
            "role": "OWNER",
        },
    )
    assert injected.status_code == 422


@pytest.mark.integration
def test_login_negative_cases_and_inactive_user(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    _register(live_api_client, email="bob@acme.com", slug="bob-org")

    ok = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "BOB@acme.com", "password": "SecurePass123"},
    )
    assert ok.status_code == 200

    wrong_pw = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "bob@acme.com", "password": "WrongPassword1"},
    )
    unknown = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@acme.com", "password": "WrongPassword1"},
    )
    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    # Generic error message prevents email enumeration.
    assert wrong_pw.json()["error"]["message"] == unknown.json()["error"]["message"]

    # Inactive user cannot authenticate.
    with admin_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE email = 'bob@acme.com'"))
    inactive = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "bob@acme.com", "password": "SecurePass123"},
    )
    assert inactive.status_code == 401

    # Missing/malformed token rejected.
    assert live_api_client.get("/api/v1/auth/me").status_code == 401
    assert (
        live_api_client.get("/api/v1/auth/me", headers=_auth_header("not.a.jwt")).status_code == 401
    )


@pytest.mark.integration
def test_refresh_rotation_reuse_detection_and_logout(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    reg = _register(live_api_client, email="rot@acme.com", slug="rot-org")
    r1 = reg["refresh_token"]

    # Rotate r1 -> r2.
    res1 = live_api_client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert res1.status_code == 200
    r2 = res1.json()["refresh_token"]
    assert r2 != r1

    # Reusing already-rotated r1 triggers reuse detection and revokes family (including r2).
    reuse = live_api_client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    after_reuse = live_api_client.post("/api/v1/auth/refresh", json={"refresh_token": r2})
    assert after_reuse.status_code == 401

    # Fresh login -> logout revokes refresh token.
    login = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "rot@acme.com", "password": "SecurePass123"},
    )
    r3 = login.json()["refresh_token"]
    at3 = login.json()["access_token"]
    lo = live_api_client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": r3},
        headers=_auth_header(at3),
    )
    assert lo.status_code == 204
    assert (
        live_api_client.post("/api/v1/auth/refresh", json={"refresh_token": r3}).status_code == 401
    )

    # Expired refresh token rejected.
    login2 = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "rot@acme.com", "password": "SecurePass123"},
    )
    r4 = login2.json()["refresh_token"]
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE refresh_tokens SET expires_at = :exp WHERE revoked_at IS NULL"),
            {"exp": datetime.now(tz=UTC) - timedelta(minutes=5)},
        )
    exp_resp = live_api_client.post("/api/v1/auth/refresh", json={"refresh_token": r4})
    assert exp_resp.status_code == 401
    assert exp_resp.json()["error"]["code"] == "REFRESH_TOKEN_EXPIRED"


@pytest.mark.integration
def test_concurrent_refresh_allows_only_one_success(
    integration_settings: Settings,
    live_api_client: TestClient,
) -> None:
    reg = _register(live_api_client, email="race@acme.com", slug="race-org")
    token = reg["refresh_token"]

    def _call_refresh(_idx: int) -> int:
        app = create_app(settings=integration_settings)
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(_call_refresh, range(2)))
    assert statuses == [200, 401]


@pytest.mark.integration
def test_full_invitation_lifecycle_rbac_and_last_owner_protection(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    owner_data = _register(live_api_client, email="owner@rbac.com", slug="rbac-org")
    org_id = owner_data["active_organization"]["id"]
    owner_headers = _auth_header(owner_data["access_token"])

    # Invite ADMIN, ANALYST, SUPPORT_AGENT, VIEWER and accept each as a new user.
    role_tokens: dict[str, dict[str, Any]] = {"OWNER": owner_data}
    for role in (RoleName.ADMIN, RoleName.ANALYST, RoleName.SUPPORT_AGENT, RoleName.VIEWER):
        email = f"{role.value.lower()}@rbac.com"
        inv_resp = live_api_client.post(
            f"/api/v1/organizations/{org_id}/invitations",
            json={"email": email, "role": role.value},
            headers=owner_headers,
        )
        assert inv_resp.status_code == 201, inv_resp.text
        inv_token = inv_resp.json()["invitation_token"]
        assert inv_token is not None

        # Duplicate pending invitation rejected.
        dup_inv = live_api_client.post(
            f"/api/v1/organizations/{org_id}/invitations",
            json={"email": email, "role": role.value},
            headers=owner_headers,
        )
        assert dup_inv.status_code == 409

        acc = live_api_client.post(
            "/api/v1/invitations/accept",
            json={
                "token": inv_token,
                "full_name": f"{role.value} User",
                "password": "SecurePass123",
            },
        )
        assert acc.status_code == 200, acc.text
        # Reused invitation token rejected.
        reuse = live_api_client.post(
            "/api/v1/invitations/accept",
            json={"token": inv_token, "full_name": "Again", "password": "SecurePass123"},
        )
        assert reuse.status_code == 409

        login = live_api_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "SecurePass123"},
        )
        assert login.status_code == 200
        role_tokens[role.value] = login.json()

    # Revoked & expired & invalid invitation tests.
    rev_inv = live_api_client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        json={"email": "revoked@rbac.com", "role": "VIEWER"},
        headers=owner_headers,
    )
    rev_id = rev_inv.json()["id"]
    rev_tok = rev_inv.json()["invitation_token"]
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_id}/invitations/{rev_id}/revoke",
            headers=owner_headers,
        ).status_code
        == 200
    )
    assert (
        live_api_client.post(
            "/api/v1/invitations/accept",
            json={"token": rev_tok, "full_name": "No", "password": "SecurePass123"},
        ).status_code
        == 409
    )

    exp_inv = live_api_client.post(
        f"/api/v1/organizations/{org_id}/invitations",
        json={"email": "expired@rbac.com", "role": "VIEWER"},
        headers=owner_headers,
    )
    exp_id = uuid.UUID(exp_inv.json()["id"])
    exp_tok = exp_inv.json()["invitation_token"]
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE organization_invitations SET expires_at = :exp WHERE id = :id"),
            {"exp": datetime.now(tz=UTC) - timedelta(hours=1), "id": exp_id},
        )
    assert (
        live_api_client.post(
            "/api/v1/invitations/accept",
            json={"token": exp_tok, "full_name": "Late", "password": "SecurePass123"},
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            "/api/v1/invitations/accept",
            json={"token": "x" * 32, "full_name": "Bad", "password": "SecurePass123"},
        ).status_code
        == 404
    )

    # RBAC matrix enforcement across all 5 roles.
    members = live_api_client.get(
        f"/api/v1/organizations/{org_id}/members", headers=owner_headers
    ).json()
    by_email = {m["email"]: m for m in members}
    owner_mem_id = by_email["owner@rbac.com"]["membership_id"]
    admin_mem_id = by_email["admin@rbac.com"]["membership_id"]
    viewer_mem_id = by_email["viewer@rbac.com"]["membership_id"]

    # ADMIN can update org settings, read members & audit logs, invite VIEWER...
    admin_headers = _auth_header(role_tokens["ADMIN"]["access_token"])
    assert (
        live_api_client.patch(
            f"/api/v1/organizations/{org_id}",
            json={"churn_inactivity_days": 120},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        live_api_client.get(
            f"/api/v1/organizations/{org_id}/audit-logs", headers=admin_headers
        ).status_code
        == 200
    )
    # ...but ADMIN CANNOT invite OWNER/ADMIN, demote OWNER, or transfer ownership!
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_id}/invitations",
            json={"email": "bad_owner@rbac.com", "role": "OWNER"},
            headers=admin_headers,
        ).status_code
        == 403
    )
    assert (
        live_api_client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_mem_id}/role",
            json={"role": "VIEWER"},
            headers=admin_headers,
        ).status_code
        == 403
    )
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_id}/transfer-ownership",
            json={"target_membership_id": admin_mem_id},
            headers=admin_headers,
        ).status_code
        == 403
    )

    # ANALYST, SUPPORT_AGENT, VIEWER cannot modify org, view members, or read audit logs.
    for low_role in ("ANALYST", "SUPPORT_AGENT", "VIEWER"):
        lh = _auth_header(role_tokens[low_role]["access_token"])
        assert live_api_client.get(f"/api/v1/organizations/{org_id}", headers=lh).status_code == 200
        assert (
            live_api_client.patch(
                f"/api/v1/organizations/{org_id}", json={"name": "Nope"}, headers=lh
            ).status_code
            == 403
        )
        assert (
            live_api_client.get(f"/api/v1/organizations/{org_id}/members", headers=lh).status_code
            == 403
        )
        assert (
            live_api_client.get(
                f"/api/v1/organizations/{org_id}/audit-logs", headers=lh
            ).status_code
            == 403
        )
        assert (
            live_api_client.get(
                f"/api/v1/organizations/{org_id}/permissions", headers=lh
            ).status_code
            == 200
        )

    # Last OWNER cannot be demoted or removed.
    assert (
        live_api_client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_mem_id}/role",
            json={"role": "ADMIN"},
            headers=owner_headers,
        ).status_code
        == 409
    )
    assert (
        live_api_client.delete(
            f"/api/v1/organizations/{org_id}/members/{owner_mem_id}",
            headers=owner_headers,
        ).status_code
        == 409
    )

    # Authorized OWNER transfer swaps OWNER -> ADMIN atomically.
    transfer = live_api_client.post(
        f"/api/v1/organizations/{org_id}/transfer-ownership",
        json={"target_membership_id": admin_mem_id},
        headers=owner_headers,
    )
    assert transfer.status_code == 200
    assert transfer.json()["roles"] == ["OWNER"]

    # Former owner (now ADMIN) can no longer transfer ownership.
    assert (
        live_api_client.post(
            f"/api/v1/organizations/{org_id}/transfer-ownership",
            json={"target_membership_id": viewer_mem_id},
            headers=owner_headers,
        ).status_code
        == 403
    )

    # Audit log contains recorded events and ZERO plaintext secrets/tokens.
    audit_resp = live_api_client.get(
        f"/api/v1/organizations/{org_id}/audit-logs",
        headers=admin_headers,
    )
    assert audit_resp.status_code == 200
    audit_text = audit_resp.text
    assert "SecurePass123" not in audit_text
    assert rev_tok not in audit_text
    actions = {entry["action"] for entry in audit_resp.json()}
    assert "organization.created" in actions
    assert "invitation.created" in actions
    assert "invitation.accepted" in actions
    assert "organization.ownership_transferred" in actions
