"""Organization, membership, invitation, RBAC permissions, and audit-log endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthenticatedPrincipal,
    get_current_principal,
    get_optional_current_principal,
    get_org_principal,
)
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.organization import (
    AuditLogResponse,
    InvitationAcceptRequest,
    InvitationActionResponse,
    InvitationCreateRequest,
    InvitationRejectRequest,
    InvitationResponse,
    MemberResponse,
    MemberRoleUpdateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    OwnershipTransferRequest,
    PermissionsResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.organization import (
    accept_invitation,
    create_invitation,
    get_organization,
    get_permissions_response,
    list_audit_logs,
    list_members,
    list_user_organizations,
    reject_invitation,
    remove_member,
    revoke_invitation,
    transfer_ownership,
    update_member_role,
    update_organization,
)

organizations_router = APIRouter(prefix="/organizations", tags=["Organizations"])
invitations_router = APIRouter(prefix="/invitations", tags=["Invitations"])


@organizations_router.get(
    "",
    response_model=list[OrganizationResponse],
    summary="List organizations where caller holds active membership",
)
def get_my_organizations(
    auth: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OrganizationResponse]:
    orgs = list_user_organizations(db, user_id=auth.user.id)
    return [OrganizationResponse.model_validate(o) for o in orgs]


@organizations_router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Get organization details (requires active membership & org:read)",
)
def read_organization(
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> OrganizationResponse:
    return OrganizationResponse.model_validate(get_organization(db, principal))


@organizations_router.patch(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Update organization settings (requires org:update)",
)
def patch_organization(
    payload: OrganizationUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> OrganizationResponse:
    return OrganizationResponse.model_validate(update_organization(db, principal, payload))


@organizations_router.get(
    "/{organization_id}/members",
    response_model=list[MemberResponse],
    summary="List organization members (requires members:read)",
)
def read_members(
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MemberResponse]:
    return list_members(db, principal)


@organizations_router.post(
    "/{organization_id}/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a member to the organization (requires members:invite)",
)
def invite_member(
    payload: InvitationCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InvitationResponse:
    return create_invitation(db, principal, payload, settings)


@organizations_router.post(
    "/{organization_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationActionResponse,
    summary="Revoke a pending invitation (requires members:invite)",
)
def revoke_org_invitation(
    invitation_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationActionResponse:
    return revoke_invitation(db, principal, invitation_id)


@organizations_router.patch(
    "/{organization_id}/members/{membership_id}/role",
    response_model=MemberResponse,
    summary="Update a member role (requires members:update_role; OWNER-exclusive for OWNER/ADMIN)",
)
def patch_member_role(
    membership_id: uuid.UUID,
    payload: MemberRoleUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    return update_member_role(db, principal, membership_id, payload.role)


@organizations_router.delete(
    "/{organization_id}/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a member (requires members:remove; protects last OWNER)",
)
def delete_member(
    membership_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    remove_member(db, principal, membership_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@organizations_router.post(
    "/{organization_id}/transfer-ownership",
    response_model=MemberResponse,
    summary="Transfer organization ownership (OWNER-exclusive)",
)
def post_transfer_ownership(
    payload: OwnershipTransferRequest,
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    return transfer_ownership(db, principal, payload.target_membership_id)


@organizations_router.get(
    "/{organization_id}/permissions",
    response_model=PermissionsResponse,
    summary="Get caller's effective roles and permissions in the organization",
)
def read_permissions(
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
) -> PermissionsResponse:
    return get_permissions_response(principal)


@organizations_router.get(
    "/{organization_id}/audit-logs",
    response_model=list[AuditLogResponse],
    summary="List organization audit logs with optional filters and pagination (audit:read)",
)
def read_audit_logs(
    principal: Annotated[TenantPrincipal, Depends(get_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    action: Annotated[str | None, Query(max_length=120)] = None,
    resource_type: Annotated[str | None, Query(max_length=80)] = None,
    actor_user_id: Annotated[uuid.UUID | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditLogResponse]:
    logs = list_audit_logs(
        db,
        principal,
        action=action,
        resource_type=resource_type,
        actor_user_id=actor_user_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return [AuditLogResponse.model_validate(entry) for entry in logs]


@invitations_router.post(
    "/accept",
    response_model=InvitationActionResponse,
    summary="Accept a pending organization invitation",
)
def post_accept_invitation(
    payload: InvitationAcceptRequest,
    auth: Annotated[AuthenticatedPrincipal | None, Depends(get_optional_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationActionResponse:
    return accept_invitation(
        db,
        payload,
        authenticated_user=auth.user if auth is not None else None,
    )


@invitations_router.post(
    "/reject",
    response_model=InvitationActionResponse,
    summary="Reject a pending organization invitation",
)
def post_reject_invitation(
    payload: InvitationRejectRequest,
    auth: Annotated[AuthenticatedPrincipal | None, Depends(get_optional_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationActionResponse:
    return reject_invitation(
        db,
        payload.token,
        authenticated_user=auth.user if auth is not None else None,
    )
