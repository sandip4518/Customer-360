"""Reusable FastAPI dependencies for authentication, tenant context, and RBAC."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import AccessTokenClaims, InvalidTokenError, decode_access_token
from app.db.session import get_db
from app.models.identity import User
from app.services.authorization import TenantPrincipal, resolve_org_principal

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Verified user account + validated JWT claims."""

    user: User
    claims: AccessTokenClaims


def _authenticate_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    settings: Settings,
) -> AuthenticatedPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError(message="Authentication required.", code="MISSING_TOKEN")

    try:
        claims = decode_access_token(credentials.credentials, settings)
    except InvalidTokenError as exc:
        raise UnauthorizedError(message=exc.message, code=exc.code) from exc

    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError(message="Invalid authentication credentials.", code="INVALID_TOKEN")

    return AuthenticatedPrincipal(user=user, claims=claims)


def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedPrincipal:
    """Require a valid Bearer JWT and active user account."""
    return _authenticate_credentials(credentials, db, settings)


def get_optional_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedPrincipal | None:
    """Authenticate Bearer JWT if provided; return None when no Authorization header is sent."""
    if credentials is None:
        return None
    return _authenticate_credentials(credentials, db, settings)


def get_org_principal(
    organization_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> TenantPrincipal:
    """Resolve and verify active organization membership & bind transaction-local RLS context."""
    return resolve_org_principal(
        db,
        user_id=auth.user.id,
        organization_id=organization_id,
    )


def get_active_org_principal(
    auth: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> TenantPrincipal:
    """Derive active tenant strictly from verified JWT org_id claim and bind RLS context.

    Never trusts a client-supplied organization_id in headers, query params, forms, or files.
    """
    if auth.claims.org_id is None:
        raise ForbiddenError(
            message="No active organization context associated with this session.",
            code="MEMBERSHIP_REQUIRED",
        )
    return resolve_org_principal(
        db,
        user_id=auth.user.id,
        organization_id=auth.claims.org_id,
    )
