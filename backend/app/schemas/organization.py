"""Pydantic v2 request and response schemas for organizations, memberships, and audit logs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.permissions import RoleName
from app.core.security import validate_password_strength


class OrganizationResponse(BaseModel):
    """Full organization response DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    default_currency: str
    timezone: str
    churn_inactivity_days: int
    retention_days: int | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class OrganizationUpdateRequest(BaseModel):
    """Allowed organization settings update fields."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    default_currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    churn_inactivity_days: int | None = Field(default=None, ge=1, le=3650)
    retention_days: int | None = Field(default=None, ge=1, le=36500)

    @field_validator("default_currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not re.match(r"^[A-Z]{3}$", cleaned):
            raise ValueError("default_currency must be a 3-letter uppercase ISO 4217 code.")
        return cleaned


class MemberResponse(BaseModel):
    """Organization member detail with assigned role names."""

    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    status: str
    roles: list[str]
    created_at: datetime


class InvitationCreateRequest(BaseModel):
    """Request to invite a user email into an organization with a specified role."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: RoleName


class InvitationResponse(BaseModel):
    """Invitation metadata response (raw token returned only when dev flag enabled)."""

    id: uuid.UUID
    organization_id: uuid.UUID
    email: str
    role: str
    status: str
    expires_at: datetime
    created_at: datetime
    invitation_token: str | None = None


class InvitationAcceptRequest(BaseModel):
    """Accept an invitation token (supports existing authenticated user or new account signup)."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=256)
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_optional_password(cls, value: str | None) -> str | None:
        if value is not None:
            validate_password_strength(value)
        return value


class InvitationRejectRequest(BaseModel):
    """Reject a pending invitation token."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=256)


class InvitationActionResponse(BaseModel):
    """Result returned after accepting, rejecting, or revoking an invitation."""

    invitation_id: uuid.UUID
    organization_id: uuid.UUID
    status: str
    membership_id: uuid.UUID | None = None
    role: str | None = None


class MemberRoleUpdateRequest(BaseModel):
    """Update a member's organization role."""

    model_config = ConfigDict(extra="forbid")

    role: RoleName


class OwnershipTransferRequest(BaseModel):
    """Explicit OWNER-exclusive ownership transfer to an existing active member."""

    model_config = ConfigDict(extra="forbid")

    target_membership_id: uuid.UUID


class PermissionsResponse(BaseModel):
    """Effective roles and permissions for the caller inside the specified organization."""

    organization_id: uuid.UUID
    roles: list[str]
    permissions: list[str]
    role_matrix: dict[str, list[str]] | None = None


class AuditLogResponse(BaseModel):
    """Append-only audit log entry DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: uuid.UUID | None
    request_id: str | None
    metadata_json: dict[str, Any]
    created_at: datetime
