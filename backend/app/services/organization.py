"""Organization, membership, invitation, ownership-transfer, and audit-query services."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    ResourceNotFoundError,
    UnauthorizedError,
    ValidationAppError,
)
from app.core.permissions import ROLE_PERMISSIONS, Permission, RoleName
from app.core.security import (
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    normalize_email,
)
from app.db.tenant import set_security_context, set_user_context
from app.models.audit import AuditLog
from app.models.identity import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    Role,
    User,
    UserRole,
)
from app.schemas.organization import (
    InvitationAcceptRequest,
    InvitationActionResponse,
    InvitationCreateRequest,
    InvitationResponse,
    MemberResponse,
    OrganizationUpdateRequest,
    PermissionsResponse,
)
from app.services.audit import record_audit_event
from app.services.authorization import (
    TenantPrincipal,
    ensure_can_assign_role,
    ensure_can_modify_member_role,
    ensure_can_remove_member,
    require_permission,
)


def list_user_organizations(session: Session, *, user_id: uuid.UUID) -> list[Organization]:
    """Return active organizations where the authenticated user holds active membership."""
    set_user_context(session, user_id)
    rows = (
        session.execute(
            select(Organization)
            .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
            .where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == "active",
            )
            .order_by(Organization.created_at.asc())
        )
        .scalars()
        .all()
    )
    return list(rows)


def get_organization(session: Session, principal: TenantPrincipal) -> Organization:
    require_permission(principal, Permission.ORG_READ)
    org = session.execute(
        select(Organization).where(Organization.id == principal.organization_id)
    ).scalar_one_or_none()
    if org is None:
        raise ResourceNotFoundError("Organization not found.")
    return org


def update_organization(
    session: Session,
    principal: TenantPrincipal,
    payload: OrganizationUpdateRequest,
) -> Organization:
    require_permission(principal, Permission.ORG_UPDATE)
    org = get_organization(session, principal)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is not None:
            setattr(org, field, value.strip() if isinstance(value, str) else value)
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="organization.updated",
        resource_type="organization",
        resource_id=principal.organization_id,
        metadata={"updated_fields": sorted(changes.keys())},
    )
    session.flush()
    # Read updated attributes before commit clears transaction-local RLS context.
    set_security_context(session, user_id=principal.user_id, org_id=principal.organization_id)
    session.refresh(org)
    session.commit()
    return org


def list_members(session: Session, principal: TenantPrincipal) -> list[MemberResponse]:
    require_permission(principal, Permission.MEMBERS_READ)
    rows = session.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == principal.organization_id)
        .order_by(OrganizationMembership.created_at.asc())
    ).all()

    result: list[MemberResponse] = []
    for membership, user in rows:
        roles = (
            session.execute(
                select(Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(
                    UserRole.organization_id == principal.organization_id,
                    UserRole.user_id == user.id,
                )
            )
            .scalars()
            .all()
        )
        result.append(
            MemberResponse(
                membership_id=membership.id,
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                status=membership.status,
                roles=sorted(roles),
                created_at=membership.created_at,
            )
        )
    return result


def create_invitation(
    session: Session,
    principal: TenantPrincipal,
    payload: InvitationCreateRequest,
    settings: Settings,
) -> InvitationResponse:
    """Create a hashed, expiring invitation with role-escalation prevention."""
    ensure_can_assign_role(principal, payload.role)
    normalized = normalize_email(str(payload.email))
    now = datetime.now(tz=UTC)

    # Check existing active membership.
    existing_user = session.execute(
        select(User).where(User.email == normalized)
    ).scalar_one_or_none()
    if existing_user is not None:
        existing_mem = session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == principal.organization_id,
                OrganizationMembership.user_id == existing_user.id,
                OrganizationMembership.status == "active",
            )
        ).scalar_one_or_none()
        if existing_mem is not None:
            raise ConflictError(
                message="This user is already an active member of the organization.",
                code="MEMBER_ALREADY_EXISTS",
            )

    role = session.execute(select(Role).where(Role.name == payload.role.value)).scalar_one()
    raw_token = generate_opaque_token(32)
    invitation = OrganizationInvitation(
        organization_id=principal.organization_id,
        email=normalized,
        role_id=role.id,
        token_hash=hash_opaque_token(raw_token),
        status="pending",
        invited_by_user_id=principal.user_id,
        expires_at=now + timedelta(hours=settings.INVITATION_EXPIRE_HOURS),
    )

    try:
        session.add(invitation)
        session.flush()
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="invitation.created",
            resource_type="organization_invitation",
            resource_id=invitation.id,
            metadata={"role": role.name},
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="An active invitation already exists for this email address.",
            code="DUPLICATE_INVITATION",
        ) from exc

    return InvitationResponse(
        id=invitation.id,
        organization_id=invitation.organization_id,
        email=invitation.email,
        role=role.name,
        status=invitation.status,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
        # Returned only when explicitly enabled for dev/test (no email provider in Phase 2).
        invitation_token=raw_token if settings.EXPOSE_INVITATION_TOKEN_FOR_DEV else None,
    )


def _resolve_invitation_row(session: Session, raw_token: str) -> dict[str, object]:
    token_hash = hash_opaque_token(raw_token)
    row = (
        session.execute(
            text(
                "SELECT id, organization_id, email, role_id, status, expires_at "
                "FROM resolve_invitation_by_token_hash(:token_hash)"
            ),
            {"token_hash": token_hash},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ResourceNotFoundError("Invitation token is invalid.")
    return dict(row)


def accept_invitation(
    session: Session,
    payload: InvitationAcceptRequest,
    *,
    authenticated_user: User | None,
) -> InvitationActionResponse:
    """Accept a valid pending invitation inside the target organization's RLS context."""
    now = datetime.now(tz=UTC)
    resolved = _resolve_invitation_row(session, payload.token)

    org_id = uuid.UUID(str(resolved["organization_id"]))
    inv_id = uuid.UUID(str(resolved["id"]))
    invited_email = str(resolved["email"])
    set_security_context(
        session,
        user_id=authenticated_user.id if authenticated_user is not None else None,
        org_id=org_id,
    )

    invitation = session.execute(
        select(OrganizationInvitation).where(OrganizationInvitation.id == inv_id).with_for_update()
    ).scalar_one_or_none()
    if invitation is None:
        raise ResourceNotFoundError("Invitation token is invalid.")
    if invitation.status != "pending":
        raise ConflictError(
            message=f"Invitation cannot be accepted (status: {invitation.status}).",
            code="INVITATION_NOT_PENDING",
        )
    if invitation.expires_at <= now:
        invitation.status = "expired"
        session.commit()
        raise ConflictError(message="Invitation has expired.", code="INVITATION_EXPIRED")

    target_user = session.execute(
        select(User).where(User.email == invited_email)
    ).scalar_one_or_none()
    if target_user is not None:
        if authenticated_user is None or authenticated_user.id != target_user.id:
            raise UnauthorizedError(
                message="You must authenticate as the invited account to accept this invitation.",
                code="INVITATION_AUTH_REQUIRED",
            )
        if not target_user.is_active:
            raise ForbiddenError("Account is inactive.", code="ACCOUNT_INACTIVE")
    else:
        if not payload.full_name or not payload.password:
            raise ValidationAppError(
                message=(
                    "full_name and password are required to accept an invitation for a new user."
                )
            )
        target_user = User(
            email=invited_email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
        )
        session.add(target_user)
        session.flush()
        set_security_context(session, user_id=target_user.id, org_id=org_id)

    role = session.get(Role, invitation.role_id)
    if role is None:
        raise ResourceNotFoundError("Assigned role not found.")

    membership = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == target_user.id,
        )
    ).scalar_one_or_none()
    if membership is None:
        membership = OrganizationMembership(
            organization_id=org_id,
            user_id=target_user.id,
            status="active",
        )
        session.add(membership)
        session.flush()
    else:
        membership.status = "active"

    existing_role = session.execute(
        select(UserRole).where(
            UserRole.organization_id == org_id,
            UserRole.user_id == target_user.id,
            UserRole.role_id == role.id,
        )
    ).scalar_one_or_none()
    if existing_role is None:
        session.add(
            UserRole(
                organization_id=org_id,
                user_id=target_user.id,
                role_id=role.id,
                assigned_by_user_id=invitation.invited_by_user_id,
            )
        )

    invitation.status = "accepted"
    invitation.accepted_by_user_id = target_user.id
    invitation.accepted_at = now

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=target_user.id,
        action="invitation.accepted",
        resource_type="organization_invitation",
        resource_id=invitation.id,
        metadata={"role": role.name, "membership_id": str(membership.id)},
    )
    session.commit()

    return InvitationActionResponse(
        invitation_id=invitation.id,
        organization_id=org_id,
        status="accepted",
        membership_id=membership.id,
        role=role.name,
    )


def reject_invitation(
    session: Session,
    token: str,
    *,
    authenticated_user: User | None,
) -> InvitationActionResponse:
    """Reject a pending invitation cleanly."""
    now = datetime.now(tz=UTC)
    resolved = _resolve_invitation_row(session, token)
    org_id = uuid.UUID(str(resolved["organization_id"]))
    inv_id = uuid.UUID(str(resolved["id"]))
    set_security_context(
        session,
        user_id=authenticated_user.id if authenticated_user is not None else None,
        org_id=org_id,
    )

    invitation = session.execute(
        select(OrganizationInvitation).where(OrganizationInvitation.id == inv_id).with_for_update()
    ).scalar_one_or_none()
    if invitation is None:
        raise ResourceNotFoundError("Invitation token is invalid.")
    if invitation.status != "pending":
        raise ConflictError(
            message=f"Invitation cannot be rejected (status: {invitation.status}).",
            code="INVITATION_NOT_PENDING",
        )
    if invitation.expires_at <= now:
        invitation.status = "expired"
        session.commit()
        raise ConflictError(message="Invitation has expired.", code="INVITATION_EXPIRED")

    invitation.status = "rejected"
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=authenticated_user.id if authenticated_user is not None else None,
        action="invitation.rejected",
        resource_type="organization_invitation",
        resource_id=invitation.id,
    )
    session.commit()
    return InvitationActionResponse(
        invitation_id=invitation.id,
        organization_id=org_id,
        status="rejected",
    )


def revoke_invitation(
    session: Session,
    principal: TenantPrincipal,
    invitation_id: uuid.UUID,
) -> InvitationActionResponse:
    require_permission(principal, Permission.MEMBERS_INVITE)
    invitation = session.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if invitation is None:
        raise ResourceNotFoundError("Invitation not found.")
    if invitation.status != "pending":
        raise ConflictError(
            message=f"Only pending invitations can be revoked (status: {invitation.status}).",
            code="INVITATION_NOT_PENDING",
        )

    invitation.status = "revoked"
    invitation.revoked_at = datetime.now(tz=UTC)
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="invitation.revoked",
        resource_type="organization_invitation",
        resource_id=invitation.id,
    )
    session.commit()
    return InvitationActionResponse(
        invitation_id=invitation.id,
        organization_id=principal.organization_id,
        status="revoked",
    )


def _count_active_owners(session: Session, organization_id: uuid.UUID) -> int:
    count = session.execute(
        select(func.count(OrganizationMembership.id))
        .join(
            UserRole,
            (UserRole.organization_id == OrganizationMembership.organization_id)
            & (UserRole.user_id == OrganizationMembership.user_id),
        )
        .join(Role, Role.id == UserRole.role_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.status == "active",
            Role.name == RoleName.OWNER.value,
        )
    ).scalar_one()
    return int(count)


def update_member_role(
    session: Session,
    principal: TenantPrincipal,
    membership_id: uuid.UUID,
    new_role_name: RoleName,
) -> MemberResponse:
    membership = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("Membership not found.")

    current_role_rows = session.execute(
        select(UserRole, Role)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.organization_id == principal.organization_id,
            UserRole.user_id == membership.user_id,
        )
    ).all()
    current_roles = frozenset(r.name for _ur, r in current_role_rows)
    ensure_can_modify_member_role(principal, current_roles, new_role_name)

    if (
        RoleName.OWNER.value in current_roles
        and new_role_name != RoleName.OWNER
        and _count_active_owners(session, principal.organization_id) <= 1
    ):
        raise ConflictError(
            message="Cannot demote the last active OWNER of the organization.",
            code="LAST_OWNER_PROTECTED",
        )

    target_role = session.execute(select(Role).where(Role.name == new_role_name.value)).scalar_one()
    for ur, _r in current_role_rows:
        session.delete(ur)
    session.flush()
    session.add(
        UserRole(
            organization_id=principal.organization_id,
            user_id=membership.user_id,
            role_id=target_role.id,
            assigned_by_user_id=principal.user_id,
        )
    )

    user = session.get(User, membership.user_id)
    assert user is not None

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="member.role_updated",
        resource_type="organization_membership",
        resource_id=membership.id,
        metadata={"previous_roles": sorted(current_roles), "new_role": target_role.name},
    )
    session.commit()

    return MemberResponse(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=membership.status,
        roles=[target_role.name],
        created_at=membership.created_at,
    )


def remove_member(
    session: Session,
    principal: TenantPrincipal,
    membership_id: uuid.UUID,
) -> None:
    membership = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("Membership not found.")

    target_roles = frozenset(
        session.execute(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.organization_id == principal.organization_id,
                UserRole.user_id == membership.user_id,
            )
        )
        .scalars()
        .all()
    )
    ensure_can_remove_member(principal, target_roles)

    if (
        RoleName.OWNER.value in target_roles
        and _count_active_owners(session, principal.organization_id) <= 1
    ):
        raise ConflictError(
            message="Cannot remove the last active OWNER of the organization.",
            code="LAST_OWNER_PROTECTED",
        )

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="member.removed",
        resource_type="organization_membership",
        resource_id=membership.id,
        metadata={"removed_user_id": str(membership.user_id), "roles": sorted(target_roles)},
    )
    session.delete(membership)
    session.commit()


def transfer_ownership(
    session: Session,
    principal: TenantPrincipal,
    target_membership_id: uuid.UUID,
) -> MemberResponse:
    """Explicit OWNER-exclusive workflow transferring OWNER role to another active member."""
    require_permission(principal, Permission.ORG_TRANSFER_OWNERSHIP)
    if not principal.is_owner():
        raise ForbiddenError(
            message="Only an organization OWNER may transfer ownership.",
            code="OWNER_REQUIRED",
        )

    target = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.id == target_membership_id,
            OrganizationMembership.organization_id == principal.organization_id,
            OrganizationMembership.status == "active",
        )
    ).scalar_one_or_none()
    if target is None:
        raise ResourceNotFoundError("Target active membership not found.")
    if target.user_id == principal.user_id:
        raise ConflictError(
            message="Cannot transfer ownership to yourself.",
            code="OWNERSHIP_TRANSFER_INVALID",
        )

    owner_role = session.execute(select(Role).where(Role.name == RoleName.OWNER.value)).scalar_one()
    admin_role = session.execute(select(Role).where(Role.name == RoleName.ADMIN.value)).scalar_one()

    # Promote target to OWNER and demote current owner to ADMIN atomically.
    for uid, new_role in ((target.user_id, owner_role), (principal.user_id, admin_role)):
        existing_roles = (
            session.execute(
                select(UserRole).where(
                    UserRole.organization_id == principal.organization_id,
                    UserRole.user_id == uid,
                )
            )
            .scalars()
            .all()
        )
        for er in existing_roles:
            session.delete(er)
        session.flush()
        session.add(
            UserRole(
                organization_id=principal.organization_id,
                user_id=uid,
                role_id=new_role.id,
                assigned_by_user_id=principal.user_id,
            )
        )

    target_user = session.get(User, target.user_id)
    assert target_user is not None

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="organization.ownership_transferred",
        resource_type="organization",
        resource_id=principal.organization_id,
        metadata={"new_owner_user_id": str(target.user_id)},
    )
    session.commit()

    return MemberResponse(
        membership_id=target.id,
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        status=target.status,
        roles=[RoleName.OWNER.value],
        created_at=target.created_at,
    )


def get_permissions_response(principal: TenantPrincipal) -> PermissionsResponse:
    matrix: dict[str, list[str]] | None = None
    if principal.has_permission(Permission.ROLES_READ):
        matrix = {r.value: sorted(p.value for p in perms) for r, perms in ROLE_PERMISSIONS.items()}
    return PermissionsResponse(
        organization_id=principal.organization_id,
        roles=sorted(principal.roles),
        permissions=sorted(p.value for p in principal.permissions),
        role_matrix=matrix,
    )


def list_audit_logs(
    session: Session,
    principal: TenantPrincipal,
    *,
    action: str | None = None,
    resource_type: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    require_permission(principal, Permission.AUDIT_READ)
    stmt = select(AuditLog).where(AuditLog.organization_id == principal.organization_id)
    if action is not None and action.strip():
        stmt = stmt.where(AuditLog.action == action.strip())
    if resource_type is not None and resource_type.strip():
        stmt = stmt.where(AuditLog.resource_type == resource_type.strip())
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if date_from is not None:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AuditLog.created_at <= date_to)
    bounded_limit = max(1, min(limit, 500))
    bounded_offset = max(0, offset)
    rows = (
        session.execute(
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(bounded_offset)
            .limit(bounded_limit)
        )
        .scalars()
        .all()
    )
    return list(rows)
