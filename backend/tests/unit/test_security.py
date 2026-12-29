"""Unit tests for Argon2id password hashing, JWT validation, opaque tokens, and RBAC matrix."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.core.permissions import (
    OWNER_EXCLUSIVE_ROLES,
    ROLE_PERMISSIONS,
    Permission,
    RoleName,
    permissions_for_role,
)
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    normalize_email,
    validate_password_strength,
    verify_password,
)


@pytest.mark.unit
def test_argon2id_hash_verify_and_no_plaintext() -> None:
    plain = "StrongPass123"
    hashed = hash_password(plain)
    assert hashed.startswith("$argon2id$")
    assert plain not in hashed
    assert verify_password(plain, hashed) is True
    assert verify_password("WrongPass123", hashed) is False
    assert verify_password(plain, "not-a-valid-hash") is False


@pytest.mark.unit
@pytest.mark.parametrize("bad_pw", ["short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere"])
def test_weak_passwords_rejected(bad_pw: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(bad_pw)


@pytest.mark.unit
def test_opaque_token_entropy_and_hashing() -> None:
    t1 = generate_opaque_token(32)
    t2 = generate_opaque_token(32)
    assert t1 != t2
    assert len(t1) >= 40
    h1 = hash_opaque_token(t1)
    assert len(h1) == 64
    assert h1 == hash_opaque_token(t1)
    assert t1 not in h1


@pytest.mark.unit
def test_email_normalization() -> None:
    assert normalize_email("  Alice.Smith@Example.COM ") == "alice.smith@example.com"


@pytest.mark.unit
def test_jwt_create_and_decode_roundtrip(unit_settings: Settings) -> None:
    uid = uuid.uuid4()
    oid = uuid.uuid4()
    token, expires_in = create_access_token(user_id=uid, org_id=oid, settings=unit_settings)
    assert expires_in == unit_settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    claims = decode_access_token(token, unit_settings)
    assert claims.user_id == uid
    assert claims.org_id == oid
    # Ensure zero PII/password claims leaked into JWT payload.
    raw_claims = jwt.decode(token, options={"verify_signature": False})
    assert "email" not in raw_claims
    assert "password" not in raw_claims


@pytest.mark.unit
def test_jwt_rejects_expired_tampered_wrong_issuer_audience_and_alg(
    unit_settings: Settings,
) -> None:
    uid = uuid.uuid4()
    past = datetime.now(tz=UTC) - timedelta(hours=2)
    expired_token, _ = create_access_token(
        user_id=uid, org_id=None, settings=unit_settings, now=past
    )
    with pytest.raises(InvalidTokenError) as exc:
        decode_access_token(expired_token, unit_settings)
    assert exc.value.code == "TOKEN_EXPIRED"

    valid, _ = create_access_token(user_id=uid, org_id=None, settings=unit_settings)
    tampered = valid[:-2] + ("AA" if not valid.endswith("AA") else "BB")
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered, unit_settings)

    other_iss = unit_settings.model_copy(update={"JWT_ISSUER": "evil-issuer"})
    with pytest.raises(InvalidTokenError):
        decode_access_token(valid, other_iss)

    other_aud = unit_settings.model_copy(update={"JWT_AUDIENCE": "other-client"})
    with pytest.raises(InvalidTokenError):
        decode_access_token(valid, other_aud)

    wrong_alg_token = jwt.encode(
        {
            "sub": str(uid),
            "type": "access",
            "jti": str(uuid.uuid4()),
            "iss": unit_settings.JWT_ISSUER,
            "aud": unit_settings.JWT_AUDIENCE,
            "iat": int(datetime.now(tz=UTC).timestamp()),
            "exp": int((datetime.now(tz=UTC) + timedelta(minutes=15)).timestamp()),
        },
        "",
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(wrong_alg_token, unit_settings)


@pytest.mark.unit
def test_rbac_permission_catalog_boundaries() -> None:
    assert permissions_for_role("UNKNOWN_ROLE") == frozenset()
    assert ROLE_PERMISSIONS[RoleName.OWNER] == frozenset(Permission)
    assert Permission.ORG_TRANSFER_OWNERSHIP not in ROLE_PERMISSIONS[RoleName.ADMIN]
    assert RoleName.OWNER in OWNER_EXCLUSIVE_ROLES
    assert RoleName.ADMIN in OWNER_EXCLUSIVE_ROLES
    assert Permission.ORG_UPDATE not in ROLE_PERMISSIONS[RoleName.ANALYST]
    assert Permission.MEMBERS_INVITE not in ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT]
    assert ROLE_PERMISSIONS[RoleName.VIEWER] == frozenset(
        {
            Permission.ORG_READ,
            Permission.SOURCE_SYSTEMS_READ,
            Permission.INGESTION_READ,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_SEARCH,
            Permission.ML_READ,
            Permission.SEGMENTS_READ,
            Permission.SEGMENTS_MEMBERS_READ,
            Permission.INTERACTIONS_READ,
            Permission.FEEDBACK_READ,
            Permission.SUPPORT_TICKETS_READ,
            Permission.CAMPAIGNS_READ,
        }
    )
    ml_all = {
        Permission.ML_READ,
        Permission.ML_TRAIN,
        Permission.ML_PREDICT,
        Permission.ML_MANAGE,
    }
    assert ml_all.issubset(ROLE_PERMISSIONS[RoleName.ADMIN])
    assert {Permission.ML_READ, Permission.ML_TRAIN, Permission.ML_PREDICT}.issubset(
        ROLE_PERMISSIONS[RoleName.ANALYST]
    )
    assert Permission.ML_MANAGE not in ROLE_PERMISSIONS[RoleName.ANALYST]
    assert ml_all.isdisjoint(ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT])

    seg_all = {
        Permission.SEGMENTS_READ,
        Permission.SEGMENTS_CREATE,
        Permission.SEGMENTS_UPDATE,
        Permission.SEGMENTS_REFRESH,
        Permission.SEGMENTS_MANAGE,
        Permission.SEGMENTS_MEMBERS_READ,
        Permission.SEGMENTS_MEMBERS_MANAGE,
    }
    assert seg_all.issubset(ROLE_PERMISSIONS[RoleName.OWNER])
    assert seg_all.issubset(ROLE_PERMISSIONS[RoleName.ADMIN])
    assert {
        Permission.SEGMENTS_READ,
        Permission.SEGMENTS_CREATE,
        Permission.SEGMENTS_UPDATE,
        Permission.SEGMENTS_REFRESH,
        Permission.SEGMENTS_MEMBERS_READ,
    }.issubset(ROLE_PERMISSIONS[RoleName.ANALYST])
    assert Permission.SEGMENTS_MANAGE not in ROLE_PERMISSIONS[RoleName.ANALYST]
    assert Permission.SEGMENTS_MEMBERS_MANAGE not in ROLE_PERMISSIONS[RoleName.ANALYST]
    assert seg_all.isdisjoint(ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT])
    assert seg_all.intersection(ROLE_PERMISSIONS[RoleName.VIEWER]) == {
        Permission.SEGMENTS_READ,
        Permission.SEGMENTS_MEMBERS_READ,
    }

    # Phase 8 Stage 3 CX & internal-note RBAC boundaries
    cx_all = {
        Permission.INTERACTIONS_READ,
        Permission.INTERACTIONS_CREATE,
        Permission.INTERACTIONS_UPDATE,
        Permission.INTERACTIONS_MANAGE,
        Permission.INTERACTIONS_READ_INTERNAL,
        Permission.FOLLOWUPS_READ,
        Permission.FOLLOWUPS_CREATE,
        Permission.FOLLOWUPS_UPDATE,
        Permission.FOLLOWUPS_MANAGE,
        Permission.FEEDBACK_READ,
        Permission.FEEDBACK_CREATE,
        Permission.FEEDBACK_MANAGE,
    }
    assert cx_all.issubset(ROLE_PERMISSIONS[RoleName.OWNER])
    assert cx_all.issubset(ROLE_PERMISSIONS[RoleName.ADMIN])
    # Only OWNER and ADMIN hold internal_note visibility by default.
    for role in (RoleName.ANALYST, RoleName.SUPPORT_AGENT, RoleName.VIEWER):
        assert Permission.INTERACTIONS_READ_INTERNAL not in ROLE_PERMISSIONS[role]
    assert cx_all.intersection(ROLE_PERMISSIONS[RoleName.ANALYST]) == {
        Permission.INTERACTIONS_READ,
        Permission.FOLLOWUPS_READ,
        Permission.FEEDBACK_READ,
    }
    assert cx_all.intersection(ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT]) == {
        Permission.INTERACTIONS_READ,
        Permission.INTERACTIONS_CREATE,
        Permission.INTERACTIONS_UPDATE,
        Permission.FOLLOWUPS_READ,
        Permission.FOLLOWUPS_CREATE,
        Permission.FOLLOWUPS_UPDATE,
        Permission.FEEDBACK_READ,
        Permission.FEEDBACK_CREATE,
    }
    assert cx_all.intersection(ROLE_PERMISSIONS[RoleName.VIEWER]) == {
        Permission.INTERACTIONS_READ,
        Permission.FEEDBACK_READ,
    }

    # Phase 8 Stage 4 Support Ticket RBAC boundaries
    st_all = {
        Permission.SUPPORT_TICKETS_READ,
        Permission.SUPPORT_TICKETS_CREATE,
        Permission.SUPPORT_TICKETS_UPDATE,
        Permission.SUPPORT_TICKETS_ASSIGN,
        Permission.SUPPORT_TICKETS_RESOLVE,
        Permission.SUPPORT_TICKETS_CLOSE,
        Permission.SUPPORT_TICKETS_READ_EVENTS,
        Permission.SUPPORT_TICKETS_IMPORT,
    }
    assert st_all.issubset(ROLE_PERMISSIONS[RoleName.OWNER])
    assert st_all.issubset(ROLE_PERMISSIONS[RoleName.ADMIN])
    assert st_all.intersection(ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT]) == (
        st_all - {Permission.SUPPORT_TICKETS_IMPORT}
    )
    assert st_all.intersection(ROLE_PERMISSIONS[RoleName.ANALYST]) == {
        Permission.SUPPORT_TICKETS_READ,
        Permission.SUPPORT_TICKETS_READ_EVENTS,
    }
    assert st_all.intersection(ROLE_PERMISSIONS[RoleName.VIEWER]) == {
        Permission.SUPPORT_TICKETS_READ,
    }

    # Phase 8 Stage 5 Campaign Management RBAC boundaries
    camp_all = {
        Permission.CAMPAIGNS_READ,
        Permission.CAMPAIGNS_CREATE,
        Permission.CAMPAIGNS_UPDATE,
        Permission.CAMPAIGNS_MANAGE,
        Permission.CAMPAIGNS_ACTIVATE,
        Permission.CAMPAIGNS_MANAGE_AUDIENCE,
        Permission.CAMPAIGNS_READ_EVENTS,
        Permission.CAMPAIGNS_IMPORT,
    }
    assert camp_all.issubset(ROLE_PERMISSIONS[RoleName.OWNER])
    assert camp_all.issubset(ROLE_PERMISSIONS[RoleName.ADMIN])
    assert camp_all.intersection(ROLE_PERMISSIONS[RoleName.ANALYST]) == {
        Permission.CAMPAIGNS_READ,
        Permission.CAMPAIGNS_READ_EVENTS,
    }
    assert camp_all.intersection(ROLE_PERMISSIONS[RoleName.SUPPORT_AGENT]) == {
        Permission.CAMPAIGNS_READ,
        Permission.CAMPAIGNS_READ_EVENTS,
    }
    assert camp_all.intersection(ROLE_PERMISSIONS[RoleName.VIEWER]) == {
        Permission.CAMPAIGNS_READ,
    }
