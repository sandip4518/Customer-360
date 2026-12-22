"""Centralized RBAC authorization and server-side tenant membership verification."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError
from app.core.permissions import (
    OWNER_EXCLUSIVE_ROLES,
    Permission,
    RoleName,
    permissions_for_role,
)
from app.db.tenant import set_security_context
from app.models.identity import OrganizationMembership, Role, UserRole


@dataclass(frozen=True, slots=True)
class TenantPrincipal:
    """Verified server-derived identity, organization membership, and effective permissions."""

    user_id: uuid.UUID
    organization_id: uuid.UUID
    membership_id: uuid.UUID
    roles: frozenset[str]
    permissions: frozenset[Permission]

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions

    def is_owner(self) -> bool:
        return RoleName.OWNER.value in self.roles


def resolve_org_principal(
    session: Session,
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> TenantPrincipal:
    """Verify active organization membership and bind transaction-local RLS context.

    Raises ForbiddenError if the user has no active membership in the requested organization.
    """
    set_security_context(session, user_id=user_id, org_id=organization_id)

    membership = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ForbiddenError(
            message="Active organization membership required.",
            code="MEMBERSHIP_REQUIRED",
        )

    role_names = (
        session.execute(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.organization_id == organization_id,
                UserRole.user_id == user_id,
            )
        )
        .scalars()
        .all()
    )

    roles = frozenset(role_names)
    perms: set[Permission] = set()
    for role_name in roles:
        perms.update(permissions_for_role(role_name))

    return TenantPrincipal(
        user_id=user_id,
        organization_id=organization_id,
        membership_id=membership.id,
        roles=roles,
        permissions=frozenset(perms),
    )


def require_permission(principal: TenantPrincipal, permission: Permission) -> None:
    """Raise ForbiddenError if principal lacks the required explicit permission."""
    if not principal.has_permission(permission):
        raise ForbiddenError(
            message="Insufficient permissions for this operation.",
            code="INSUFFICIENT_PERMISSION",
        )


def ensure_can_assign_role(principal: TenantPrincipal, target_role: RoleName) -> None:
    """Prevent non-OWNER users (including ADMIN) from assigning OWNER or ADMIN roles."""
    require_permission(principal, Permission.MEMBERS_INVITE)
    if target_role in OWNER_EXCLUSIVE_ROLES and not principal.is_owner():
        raise ForbiddenError(
            message="Only an organization OWNER may assign or manage OWNER/ADMIN roles.",
            code="OWNER_REQUIRED",
        )


def ensure_can_modify_member_role(
    principal: TenantPrincipal,
    current_roles: frozenset[str],
    new_role: RoleName,
) -> None:
    """Enforce owner-exclusive restrictions when changing a member's role."""
    require_permission(principal, Permission.MEMBERS_UPDATE_ROLE)
    touches_privileged = (
        new_role in OWNER_EXCLUSIVE_ROLES
        or RoleName.OWNER.value in current_roles
        or RoleName.ADMIN.value in current_roles
    )
    if touches_privileged and not principal.is_owner():
        raise ForbiddenError(
            message="Only an organization OWNER may modify OWNER or ADMIN memberships.",
            code="OWNER_REQUIRED",
        )


def ensure_can_remove_member(
    principal: TenantPrincipal,
    target_roles: frozenset[str],
) -> None:
    """Prevent ADMIN from removing OWNER or ADMIN members."""
    require_permission(principal, Permission.MEMBERS_REMOVE)
    touches_privileged = (
        RoleName.OWNER.value in target_roles or RoleName.ADMIN.value in target_roles
    )
    if touches_privileged and not principal.is_owner():
        raise ForbiddenError(
            message="Only an organization OWNER may remove OWNER or ADMIN members.",
            code="OWNER_REQUIRED",
        )
