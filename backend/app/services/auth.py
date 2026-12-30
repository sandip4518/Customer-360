"""Authentication, registration, JWT issuance, and revocable refresh-token rotation service."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.permissions import RoleName, permissions_for_role
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    normalize_email,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.db.tenant import set_security_context, set_user_context
from app.models.identity import (
    Organization,
    OrganizationMembership,
    RefreshToken,
    Role,
    User,
    UserRole,
)
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    MembershipSummary,
    MeResponse,
    OrganizationSummary,
    RegisterRequest,
    TokenPairResponse,
    UserResponse,
)
from app.services.audit import record_audit_event

logger = logging.getLogger("app.security.auth")

GENERIC_REGISTRATION_CONFLICT_MESSAGE = (
    "Unable to complete registration with the provided details. "
    "Try signing in or using a different workspace slug."
)


def _issue_refresh_token(
    session: Session,
    *,
    user_id: uuid.UUID,
    active_organization_id: uuid.UUID | None,
    settings: Settings,
    token_family_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> tuple[str, RefreshToken]:
    current = now if now is not None else datetime.now(tz=UTC)
    raw_token = generate_opaque_token(32)
    token_row = RefreshToken(
        user_id=user_id,
        active_organization_id=active_organization_id,
        token_hash=hash_opaque_token(raw_token),
        token_family_id=token_family_id if token_family_id is not None else uuid.uuid4(),
        expires_at=current + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    session.add(token_row)
    session.flush()
    return raw_token, token_row


def _org_summary(org: Organization) -> OrganizationSummary:
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        default_currency=org.default_currency,
        timezone=org.timezone,
        is_active=org.is_active,
    )


def register_with_organization(
    session: Session,
    payload: RegisterRequest,
    settings: Settings,
) -> AuthResponse:
    """Atomically create organization, user, OWNER membership, tokens, and audit entries."""
    normalized_email = normalize_email(str(payload.email))
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(tz=UTC)

    set_security_context(session, user_id=user_id, org_id=org_id)

    owner_role = session.execute(select(Role).where(Role.name == RoleName.OWNER.value)).scalar_one()

    org = Organization(
        id=org_id,
        name=payload.organization_name,
        slug=payload.organization_slug,
        default_currency=payload.default_currency,
        timezone=payload.timezone,
    )
    user = User(
        id=user_id,
        email=normalized_email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        last_login_at=now,
    )
    membership = OrganizationMembership(
        organization_id=org_id,
        user_id=user_id,
        status="active",
    )
    user_role = UserRole(
        organization_id=org_id,
        user_id=user_id,
        role_id=owner_role.id,
        assigned_by_user_id=user_id,
    )

    try:
        session.add(org)
        session.add(user)
        session.flush()
        session.add(membership)
        session.flush()
        session.add(user_role)

        access_token, expires_in = create_access_token(
            user_id=user.id, org_id=org.id, settings=settings, now=now
        )
        raw_refresh, _ = _issue_refresh_token(
            session,
            user_id=user.id,
            active_organization_id=org.id,
            settings=settings,
            now=now,
        )

        record_audit_event(
            session,
            organization_id=org.id,
            actor_user_id=user.id,
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            metadata={"slug": org.slug},
        )
        record_audit_event(
            session,
            organization_id=org.id,
            actor_user_id=user.id,
            action="user.registered",
            resource_type="user",
            resource_id=user.id,
            metadata={"initial_role": RoleName.OWNER.value},
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        err_text = str(getattr(exc, "orig", exc)).lower()
        if "uq_organizations_slug" in err_text or "organizations_slug" in err_text:
            conflict_reason = "organization_slug_conflict"
        elif "uq_users_email" in err_text or "users_email" in err_text:
            conflict_reason = "email_conflict"
        else:
            conflict_reason = "integrity_conflict"
        # Preserve internal diagnostics without logging emails, passwords, user IDs, or org names.
        logger.info("Registration conflict rejected", extra={"conflict_reason": conflict_reason})
        raise ConflictError(
            message=GENERIC_REGISTRATION_CONFLICT_MESSAGE,
            code="REGISTRATION_UNAVAILABLE",
        ) from exc

    owner_perms = sorted(p.value for p in permissions_for_role(RoleName.OWNER.value))
    return AuthResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
        active_organization=_org_summary(org),
        roles=[RoleName.OWNER.value],
        permissions=owner_perms,
    )


def login_user(
    session: Session,
    payload: LoginRequest,
    settings: Settings,
) -> AuthResponse:
    """Authenticate user credentials with Argon2id and issue access + refresh tokens."""
    normalized_email = normalize_email(str(payload.email))
    now = datetime.now(tz=UTC)

    user = session.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if user is None:
        # Exercise Argon2id even when the account does not exist to narrow timing discrepancy.
        verify_dummy_password(payload.password)
        password_ok = False
    else:
        password_ok = verify_password(payload.password, user.password_hash)
    if user is None or not password_ok:
        record_audit_event(
            session,
            organization_id=None,
            actor_user_id=user.id if user is not None else None,
            action="auth.login_failed",
            resource_type="user",
            resource_id=user.id if user is not None else None,
            metadata={"reason": "invalid_credentials"},
        )
        session.commit()
        raise UnauthorizedError(message="Invalid email or password.", code="INVALID_CREDENTIALS")

    if not user.is_active:
        record_audit_event(
            session,
            organization_id=None,
            actor_user_id=user.id,
            action="auth.login_failed",
            resource_type="user",
            resource_id=user.id,
            metadata={"reason": "account_inactive"},
        )
        session.commit()
        raise UnauthorizedError(message="Invalid email or password.", code="INVALID_CREDENTIALS")

    # Transparently upgrade Argon2id hash parameters if library defaults change.
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    set_user_context(session, user.id)

    memberships = session.execute(
        select(OrganizationMembership, Organization)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == "active",
            Organization.is_active.is_(True),
        )
        .order_by(OrganizationMembership.created_at.asc())
    ).all()

    active_org: Organization | None = None
    if payload.organization_slug is not None:
        target_slug = payload.organization_slug.strip().lower()
        for _m, org in memberships:
            if org.slug == target_slug:
                active_org = org
                break
        if active_org is None:
            raise ForbiddenError(
                message="You do not have active membership in the requested organization.",
                code="MEMBERSHIP_REQUIRED",
            )
    elif memberships:
        active_org = memberships[0][1]

    roles: list[str] = []
    perms: list[str] = []
    if active_org is not None:
        set_security_context(session, user_id=user.id, org_id=active_org.id)
        role_rows = (
            session.execute(
                select(Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(
                    UserRole.organization_id == active_org.id,
                    UserRole.user_id == user.id,
                )
            )
            .scalars()
            .all()
        )
        roles = sorted(role_rows)
        perm_set: set[str] = set()
        for role_name in roles:
            perm_set.update(p.value for p in permissions_for_role(role_name))
        perms = sorted(perm_set)

    user.last_login_at = now
    access_token, expires_in = create_access_token(
        user_id=user.id,
        org_id=active_org.id if active_org is not None else None,
        settings=settings,
        now=now,
    )
    raw_refresh, _ = _issue_refresh_token(
        session,
        user_id=user.id,
        active_organization_id=active_org.id if active_org is not None else None,
        settings=settings,
        now=now,
    )

    record_audit_event(
        session,
        organization_id=active_org.id if active_org is not None else None,
        actor_user_id=user.id,
        action="auth.login_succeeded",
        resource_type="user",
        resource_id=user.id,
    )
    session.commit()

    return AuthResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
        active_organization=_org_summary(active_org) if active_org is not None else None,
        roles=roles,
        permissions=perms,
    )


def rotate_refresh_token(
    session: Session,
    raw_refresh_token: str,
    settings: Settings,
) -> TokenPairResponse:
    """Atomically rotate a refresh token with row locking and reuse-detection revocation."""
    token_hash = hash_opaque_token(raw_refresh_token)
    now = datetime.now(tz=UTC)

    # Row-level lock prevents concurrent refresh calls from both succeeding.
    existing = session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    ).scalar_one_or_none()
    if existing is None:
        raise UnauthorizedError(message="Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    if existing.revoked_at is not None:
        # Reuse detected: revoke entire token family to contain token theft.
        set_security_context(
            session,
            user_id=existing.user_id,
            org_id=existing.active_organization_id,
        )
        session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_family_id == existing.token_family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        record_audit_event(
            session,
            organization_id=existing.active_organization_id,
            actor_user_id=existing.user_id,
            action="auth.refresh_token_reuse_detected",
            resource_type="refresh_token_family",
            resource_id=existing.token_family_id,
        )
        session.commit()
        raise UnauthorizedError(
            message="Refresh token has been revoked.",
            code="REFRESH_TOKEN_REUSED",
        )

    if existing.expires_at <= now:
        existing.revoked_at = now
        session.commit()
        raise UnauthorizedError(
            message="Refresh token has expired.",
            code="REFRESH_TOKEN_EXPIRED",
        )

    user = session.get(User, existing.user_id)
    if user is None or not user.is_active:
        existing.revoked_at = now
        session.commit()
        raise UnauthorizedError(message="Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    # Verify active org membership still holds if bound to an org.
    active_org_id = existing.active_organization_id
    if active_org_id is not None:
        set_security_context(session, user_id=user.id, org_id=active_org_id)
        membership = session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == active_org_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.status == "active",
            )
        ).scalar_one_or_none()
        if membership is None:
            active_org_id = None

    new_raw, new_row = _issue_refresh_token(
        session,
        user_id=user.id,
        active_organization_id=active_org_id,
        settings=settings,
        token_family_id=existing.token_family_id,
        now=now,
    )
    existing.revoked_at = now
    existing.replaced_by_id = new_row.id

    access_token, expires_in = create_access_token(
        user_id=user.id,
        org_id=active_org_id,
        settings=settings,
        now=now,
    )
    record_audit_event(
        session,
        organization_id=active_org_id,
        actor_user_id=user.id,
        action="auth.refresh_token_rotated",
        resource_type="refresh_token",
        resource_id=new_row.id,
    )
    session.commit()

    return TokenPairResponse(
        access_token=access_token,
        refresh_token=new_raw,
        expires_in=expires_in,
    )


def logout_user(
    session: Session,
    *,
    user_id: uuid.UUID,
    raw_refresh_token: str,
) -> None:
    """Revoke the presented refresh token family for the authenticated user."""
    token_hash = hash_opaque_token(raw_refresh_token)
    now = datetime.now(tz=UTC)

    existing = session.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.user_id == user_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        raise UnauthorizedError(message="Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.token_family_id == existing.token_family_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    set_security_context(
        session,
        user_id=user_id,
        org_id=existing.active_organization_id,
    )
    record_audit_event(
        session,
        organization_id=existing.active_organization_id,
        actor_user_id=user_id,
        action="auth.logout",
        resource_type="refresh_token_family",
        resource_id=existing.token_family_id,
    )
    session.commit()


def build_me_response(
    session: Session,
    *,
    user: User,
    active_organization_id: uuid.UUID | None,
) -> MeResponse:
    """Return authenticated user profile and all active organization memberships."""
    set_user_context(session, user.id)
    rows = session.execute(
        select(OrganizationMembership, Organization)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(OrganizationMembership.user_id == user.id)
        .order_by(OrganizationMembership.created_at.asc())
    ).all()

    memberships: list[MembershipSummary] = []
    for membership, org in rows:
        role_names = (
            session.execute(
                select(Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(
                    UserRole.organization_id == org.id,
                    UserRole.user_id == user.id,
                )
            )
            .scalars()
            .all()
        )
        sorted_roles = sorted(role_names)
        perm_set: set[str] = set()
        for rname in sorted_roles:
            perm_set.update(p.value for p in permissions_for_role(rname))
        memberships.append(
            MembershipSummary(
                membership_id=membership.id,
                organization=_org_summary(org),
                status=membership.status,
                roles=sorted_roles,
                permissions=sorted(perm_set),
            )
        )

    return MeResponse(
        user=UserResponse.model_validate(user),
        active_organization_id=active_organization_id,
        memberships=memberships,
    )
