"""Centralized RBAC role and permission catalog (single source of truth)."""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    """Approved organization-level roles."""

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

    # Phase 3: Source Systems & Data Ingestion permissions
    SOURCE_SYSTEMS_READ = "source_systems:read"
    SOURCE_SYSTEMS_CREATE = "source_systems:create"
    SOURCE_SYSTEMS_UPDATE = "source_systems:update"
    SOURCE_SYSTEMS_DEACTIVATE = "source_systems:deactivate"
    INGESTION_UPLOAD = "ingestion:upload"
    INGESTION_READ = "ingestion:read"
    INGESTION_RETRY = "ingestion:retry"
    INGESTION_ERRORS_READ = "ingestion:errors:read"
    INGESTION_CANCEL = "ingestion:cancel"

    # Phase 4: Identity Resolution & Unified Customer Management permissions
    CUSTOMERS_READ = "customers:read"
    CUSTOMERS_SEARCH = "customers:search"
    CUSTOMERS_CREATE = "customers:create"
    CUSTOMERS_UPDATE = "customers:update"
    IDENTITY_REVIEWS_READ = "identity_reviews:read"
    IDENTITY_REVIEWS_APPROVE = "identity_reviews:approve"
    IDENTITY_REVIEWS_REJECT = "identity_reviews:reject"
    CUSTOMERS_MERGE = "customers:merge"
    CUSTOMERS_MERGE_REVERSE = "customers:merge_reverse"

    # Phase 7 Stage 5: ML Model Registry & Customer Intelligence permissions
    ML_READ = "ml:read"
    ML_TRAIN = "ml:train"
    ML_PREDICT = "ml:predict"
    ML_MANAGE = "ml:manage"

    # Phase 8 Stage 2: Customer Segmentation Lifecycle & Management permissions
    SEGMENTS_READ = "segments:read"
    SEGMENTS_CREATE = "segments:create"
    SEGMENTS_UPDATE = "segments:update"
    SEGMENTS_REFRESH = "segments:refresh"
    SEGMENTS_MANAGE = "segments:manage"
    SEGMENTS_MEMBERS_READ = "segments:members:read"
    SEGMENTS_MEMBERS_MANAGE = "segments:members:manage"

    # Phase 8 Stage 3: Customer Experience, Interactions, Follow-ups & Feedback permissions
    INTERACTIONS_READ = "interactions:read"
    INTERACTIONS_CREATE = "interactions:create"
    INTERACTIONS_UPDATE = "interactions:update"
    INTERACTIONS_MANAGE = "interactions:manage"
    INTERACTIONS_READ_INTERNAL = "interactions:read_internal"
    FOLLOWUPS_READ = "followups:read"
    FOLLOWUPS_CREATE = "followups:create"
    FOLLOWUPS_UPDATE = "followups:update"
    FOLLOWUPS_MANAGE = "followups:manage"
    FEEDBACK_READ = "feedback:read"
    FEEDBACK_CREATE = "feedback:create"
    FEEDBACK_MANAGE = "feedback:manage"

    # Phase 8 Stage 4: Support Ticket Management permissions
    SUPPORT_TICKETS_READ = "support_tickets:read"
    SUPPORT_TICKETS_CREATE = "support_tickets:create"
    SUPPORT_TICKETS_UPDATE = "support_tickets:update"
    SUPPORT_TICKETS_ASSIGN = "support_tickets:assign"
    SUPPORT_TICKETS_RESOLVE = "support_tickets:resolve"
    SUPPORT_TICKETS_CLOSE = "support_tickets:close"
    SUPPORT_TICKETS_READ_EVENTS = "support_tickets:read_events"
    SUPPORT_TICKETS_IMPORT = "support_tickets:import"

    # Phase 8 Stage 5: Campaign Management & Campaign Event Tracking permissions
    CAMPAIGNS_READ = "campaigns:read"
    CAMPAIGNS_CREATE = "campaigns:create"
    CAMPAIGNS_UPDATE = "campaigns:update"
    CAMPAIGNS_MANAGE = "campaigns:manage"
    CAMPAIGNS_ACTIVATE = "campaigns:activate"
    CAMPAIGNS_MANAGE_AUDIENCE = "campaigns:manage_audience"
    CAMPAIGNS_READ_EVENTS = "campaigns:read_events"
    CAMPAIGNS_IMPORT = "campaigns:import"


ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.OWNER: (
        "Full organization administration including ownership transfer and managing OWNER/ADMIN."
    ),
    RoleName.ADMIN: (
        "Manage ordinary organization members, invitations, settings, source systems, "
        "ingestion operations, unified customers, identity reviews, merges, and audit logs. "
        "Cannot perform owner-exclusive actions."
    ),
    RoleName.ANALYST: (
        "Read-only organization context, ingestion status/validation summaries, "
        "customer profiles/search, identity reviews, and analytics permission foundation."
    ),
    RoleName.SUPPORT_AGENT: (
        "Read-only organization context, customer profiles/search, identity review visibility, "
        "plus support permission foundation (future phases)."
    ),
    RoleName.VIEWER: (
        "Read-only access to permitted organization, ingestion metadata, and customer profiles."
    ),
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
            Permission.SOURCE_SYSTEMS_READ,
            Permission.SOURCE_SYSTEMS_CREATE,
            Permission.SOURCE_SYSTEMS_UPDATE,
            Permission.SOURCE_SYSTEMS_DEACTIVATE,
            Permission.INGESTION_UPLOAD,
            Permission.INGESTION_READ,
            Permission.INGESTION_RETRY,
            Permission.INGESTION_ERRORS_READ,
            Permission.INGESTION_CANCEL,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_SEARCH,
            Permission.CUSTOMERS_CREATE,
            Permission.CUSTOMERS_UPDATE,
            Permission.IDENTITY_REVIEWS_READ,
            Permission.IDENTITY_REVIEWS_APPROVE,
            Permission.IDENTITY_REVIEWS_REJECT,
            Permission.CUSTOMERS_MERGE,
            Permission.CUSTOMERS_MERGE_REVERSE,
            Permission.ML_READ,
            Permission.ML_TRAIN,
            Permission.ML_PREDICT,
            Permission.ML_MANAGE,
            Permission.SEGMENTS_READ,
            Permission.SEGMENTS_CREATE,
            Permission.SEGMENTS_UPDATE,
            Permission.SEGMENTS_REFRESH,
            Permission.SEGMENTS_MANAGE,
            Permission.SEGMENTS_MEMBERS_READ,
            Permission.SEGMENTS_MEMBERS_MANAGE,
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
            Permission.SUPPORT_TICKETS_READ,
            Permission.SUPPORT_TICKETS_CREATE,
            Permission.SUPPORT_TICKETS_UPDATE,
            Permission.SUPPORT_TICKETS_ASSIGN,
            Permission.SUPPORT_TICKETS_RESOLVE,
            Permission.SUPPORT_TICKETS_CLOSE,
            Permission.SUPPORT_TICKETS_READ_EVENTS,
            Permission.SUPPORT_TICKETS_IMPORT,
            Permission.CAMPAIGNS_READ,
            Permission.CAMPAIGNS_CREATE,
            Permission.CAMPAIGNS_UPDATE,
            Permission.CAMPAIGNS_MANAGE,
            Permission.CAMPAIGNS_ACTIVATE,
            Permission.CAMPAIGNS_MANAGE_AUDIENCE,
            Permission.CAMPAIGNS_READ_EVENTS,
            Permission.CAMPAIGNS_IMPORT,
        }
    ),
    RoleName.ANALYST: frozenset(
        {
            Permission.ORG_READ,
            Permission.ROLES_READ,
            Permission.ANALYTICS_READ,
            Permission.SOURCE_SYSTEMS_READ,
            Permission.INGESTION_READ,
            Permission.INGESTION_ERRORS_READ,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_SEARCH,
            Permission.IDENTITY_REVIEWS_READ,
            Permission.ML_READ,
            Permission.ML_TRAIN,
            Permission.ML_PREDICT,
            Permission.SEGMENTS_READ,
            Permission.SEGMENTS_CREATE,
            Permission.SEGMENTS_UPDATE,
            Permission.SEGMENTS_REFRESH,
            Permission.SEGMENTS_MEMBERS_READ,
            Permission.INTERACTIONS_READ,
            Permission.FOLLOWUPS_READ,
            Permission.FEEDBACK_READ,
            Permission.SUPPORT_TICKETS_READ,
            Permission.SUPPORT_TICKETS_READ_EVENTS,
            Permission.CAMPAIGNS_READ,
            Permission.CAMPAIGNS_READ_EVENTS,
        }
    ),
    RoleName.SUPPORT_AGENT: frozenset(
        {
            Permission.ORG_READ,
            Permission.ROLES_READ,
            Permission.SUPPORT_READ,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_SEARCH,
            Permission.IDENTITY_REVIEWS_READ,
            Permission.INTERACTIONS_READ,
            Permission.INTERACTIONS_CREATE,
            Permission.INTERACTIONS_UPDATE,
            Permission.FOLLOWUPS_READ,
            Permission.FOLLOWUPS_CREATE,
            Permission.FOLLOWUPS_UPDATE,
            Permission.FEEDBACK_READ,
            Permission.FEEDBACK_CREATE,
            Permission.SUPPORT_TICKETS_READ,
            Permission.SUPPORT_TICKETS_CREATE,
            Permission.SUPPORT_TICKETS_UPDATE,
            Permission.SUPPORT_TICKETS_ASSIGN,
            Permission.SUPPORT_TICKETS_RESOLVE,
            Permission.SUPPORT_TICKETS_CLOSE,
            Permission.SUPPORT_TICKETS_READ_EVENTS,
            Permission.CAMPAIGNS_READ,
            Permission.CAMPAIGNS_READ_EVENTS,
        }
    ),
    RoleName.VIEWER: frozenset(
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
