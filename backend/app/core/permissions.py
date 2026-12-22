"""Centralized RBAC role and permission catalog (single source of truth)."""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    """Approved Phase 2 organization-level roles."""

    OWNER = "OWNER"
    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    SUPPORT_AGENT = "SUPPORT_AGENT"
    VIEWER = "VIEWER"


class Permission(StrEnum):
    """Explicit fine-grained permissions enforced server-side via AuthorizationService."""

    ORG_READ = "org:read"
    ORG_UPDATE = "org:update"
    ORG_TRANSFER_OWNERSHIP = "org:transfer_ownership"
    MEMBERS_READ = "members:read"
    MEMBERS_INVITE = "members:invite"
    MEMBERS_REMOVE = "members:remove"
    MEMBERS_UPDATE_ROLE = "members:update_role"
    ROLES_READ = "roles:read"
    AUDIT_READ = "audit:read"
    ANALYTICS_READ = "analytics:read"
    SUPPORT_READ = "support:read"


ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.OWNER: (
        "Full organization administration including ownership transfer and managing OWNER/ADMIN."
    ),
    RoleName.ADMIN: (
        "Manage ordinary organization members, invitations, settings, and audit logs. "
        "Cannot perform owner-exclusive actions."
    ),
    RoleName.ANALYST: (
        "Read-only organization context plus analytics permission foundation (future phases)."
    ),
    RoleName.SUPPORT_AGENT: (
        "Read-only organization context plus support permission foundation (future phases)."
    ),
    RoleName.VIEWER: "Read-only access to permitted organization resources.",
}

ROLE_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.OWNER: frozenset(Permission),
    RoleName.ADMIN: frozenset(
        {
            Permission.ORG_READ,
            Permission.ORG_UPDATE,
            Permission.MEMBERS_READ,
            Permission.MEMBERS_INVITE,
            Permission.MEMBERS_REMOVE,
            Permission.MEMBERS_UPDATE_ROLE,
            Permission.ROLES_READ,
            Permission.AUDIT_READ,
            Permission.ANALYTICS_READ,
            Permission.SUPPORT_READ,
        }
    ),
    RoleName.ANALYST: frozenset(
        {
            Permission.ORG_READ,
            Permission.ROLES_READ,
            Permission.ANALYTICS_READ,
        }
    ),
    RoleName.SUPPORT_AGENT: frozenset(
        {
            Permission.ORG_READ,
            Permission.ROLES_READ,
            Permission.SUPPORT_READ,
        }
    ),
    RoleName.VIEWER: frozenset(
        {
            Permission.ORG_READ,
        }
    ),
}

# Roles that only an OWNER may assign, modify, or remove (prevents ADMIN privilege escalation).
OWNER_EXCLUSIVE_ROLES: frozenset[RoleName] = frozenset({RoleName.OWNER, RoleName.ADMIN})

# Deterministic UUIDs for the 5 seeded system roles (keeps migrations & tests reproducible).
SEEDED_ROLE_IDS: dict[RoleName, str] = {
    RoleName.OWNER: "00000000-0000-4000-8000-000000000001",
    RoleName.ADMIN: "00000000-0000-4000-8000-000000000002",
    RoleName.ANALYST: "00000000-0000-4000-8000-000000000003",
    RoleName.SUPPORT_AGENT: "00000000-0000-4000-8000-000000000004",
    RoleName.VIEWER: "00000000-0000-4000-8000-000000000005",
}


def permissions_for_role(role_name: str) -> frozenset[Permission]:
    """Return the permission set for a known role name, else empty set (fail closed)."""
    try:
        role = RoleName(role_name)
    except ValueError:
        return frozenset()
    return ROLE_PERMISSIONS[role]
