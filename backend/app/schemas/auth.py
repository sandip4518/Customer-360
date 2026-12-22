"""Pydantic v2 request and response schemas for authentication endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_strength

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class RegisterRequest(BaseModel):
    """Atomic onboarding request: creates organization, user, and OWNER membership."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str = Field(min_length=2, max_length=150)
    organization_slug: str = Field(min_length=2, max_length=80)
    default_currency: str = Field(default="USD", min_length=3, max_length=3)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)

    @field_validator("full_name", "organization_name", "timezone")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("organization_slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SLUG_RE.match(cleaned):
            raise ValueError(
                "organization_slug must contain lowercase alphanumeric characters "
                "separated by single hyphens."
            )
        return cleaned

    @field_validator("default_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not re.match(r"^[A-Z]{3}$", cleaned):
            raise ValueError("default_currency must be a 3-letter uppercase ISO 4217 code.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        validate_password_strength(value)
        return value


class LoginRequest(BaseModel):
    """Email/password authentication request with optional target organization slug."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    organization_slug: str | None = Field(default=None, max_length=80)


class RefreshRequest(BaseModel):
    """Opaque refresh-token rotation request."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=20, max_length=256)


class LogoutRequest(BaseModel):
    """Refresh-token revocation request."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=20, max_length=256)


class UserResponse(BaseModel):
    """Public user DTO — never exposes password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class OrganizationSummary(BaseModel):
    """Compact organization summary returned with auth payloads."""

    id: uuid.UUID
    name: str
    slug: str
    default_currency: str
    timezone: str
    is_active: bool


class MembershipSummary(BaseModel):
    """Compact user membership and roles summary."""

    membership_id: uuid.UUID
    organization: OrganizationSummary
    status: str
    roles: list[str]
    permissions: list[str]


class TokenPairResponse(BaseModel):
    """Issued JWT access token and opaque refresh token pair."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class AuthResponse(TokenPairResponse):
    """Full login/register response containing tokens, user, and active org context."""

    user: UserResponse
    active_organization: OrganizationSummary | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class MeResponse(BaseModel):
    """Current authenticated user profile, memberships, and active org context."""

    user: UserResponse
    active_organization_id: uuid.UUID | None = None
    memberships: list[MembershipSummary]
