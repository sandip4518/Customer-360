"""Authentication endpoints: register, login, refresh, logout, and current-user profile."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import AuthenticatedPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_rate_limit, resolve_client_ip
from app.core.security import normalize_email
from app.db.session import get_db
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
    TokenPairResponse,
)
from app.services.auth import (
    build_me_response,
    login_user,
    logout_user,
    register_with_organization,
    rotate_refresh_token,
)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])


@auth_router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register user and create initial organization (OWNER)",
)
def register(
    request: Request,
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    client_ip = resolve_client_ip(request, settings)
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="auth_register_ip",
        identifier=client_ip,
        limit=settings.RATE_LIMIT_REGISTER_IP_MAX,
        window_seconds=settings.RATE_LIMIT_REGISTER_WINDOW_SECONDS,
    )
    return register_with_organization(db, payload, settings)


@auth_router.post(
    "/login",
    response_model=AuthResponse,
    summary="Authenticate with email and password",
)
def login(
    request: Request,
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    client_ip = resolve_client_ip(request, settings)
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="auth_login_ip",
        identifier=client_ip,
        limit=settings.RATE_LIMIT_LOGIN_IP_MAX,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    normalized_email = normalize_email(str(payload.email))
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="auth_login_ip_email",
        identifier=f"{client_ip}:{normalized_email}",
        limit=settings.RATE_LIMIT_LOGIN_ACCOUNT_MAX,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    return login_user(db, payload, settings)


@auth_router.post(
    "/refresh",
    response_model=TokenPairResponse,
    summary="Rotate refresh token and issue a new access token",
)
def refresh(
    request: Request,
    payload: RefreshRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenPairResponse:
    client_ip = resolve_client_ip(request, settings)
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="auth_refresh_ip",
        identifier=client_ip,
        limit=settings.RATE_LIMIT_REFRESH_IP_MAX,
        window_seconds=settings.RATE_LIMIT_REFRESH_WINDOW_SECONDS,
    )
    return rotate_refresh_token(db, payload.refresh_token, settings)


@auth_router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke refresh token family and log out",
)
def logout(
    payload: LogoutRequest,
    auth: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    logout_user(db, user_id=auth.user.id, raw_refresh_token=payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@auth_router.get(
    "/me",
    response_model=MeResponse,
    summary="Get authenticated user profile, memberships, and active organization",
)
def me(
    auth: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MeResponse:
    return build_me_response(
        db,
        user=auth.user,
        active_organization_id=auth.claims.org_id,
    )
