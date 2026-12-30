"""Security primitives: Argon2id hashing, JWT access tokens, CSPRNG tokens, and SHA-256."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

# Uses maintained Argon2id defaults (memory=65536 KiB, time_cost=3, parallelism=4 in argon2-cffi).
_password_hasher = PasswordHasher()
# Generated once per process with matching Argon2id parameters so login timing for unknown
# accounts exercises the same KDF work factor without committing a static hash literal.
_DUMMY_PASSWORD_HASH: str = _password_hasher.hash(secrets.token_urlsafe(32))

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128


def validate_password_strength(password: str) -> None:
    """Validate password length and basic character diversity (aligned with SECURITY.md)."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters long.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"Password must be at most {PASSWORD_MAX_LENGTH} characters long.")
    has_upper = any(ch.isupper() for ch in password)
    has_lower = any(ch.islower() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if not (has_upper and has_lower and has_digit):
        raise ValueError(
            "Password must contain at least one uppercase letter, one lowercase letter, "
            "and one digit."
        )


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash in constant time."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Execute a dummy Argon2id check for unknown accounts to narrow login timing gaps (SEC-006).

    Note: reduces gross timing discrepancy vs. skipping verification, but does not guarantee
    cryptographic constant-time execution across database lookup or OS scheduling jitter.
    """
    try:
        _password_hasher.verify(_DUMMY_PASSWORD_HASH, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return None


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if an Argon2id hash should be upgraded to current parameters."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def normalize_email(email: str) -> str:
    """Normalize an email address for storage, uniqueness, and lookup."""
    return email.strip().lower()


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a cryptographically secure URL-safe random token (>= 256 bits entropy)."""
    return secrets.token_urlsafe(nbytes)


def hash_opaque_token(token: str) -> str:
    """Hash a high-entropy opaque token (refresh or invitation) using SHA-256 hex."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from an access JWT."""

    user_id: uuid.UUID
    org_id: uuid.UUID | None
    jti: str
    issued_at: datetime
    expires_at: datetime


def create_access_token(
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID | None,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Mint a short-lived signed JWT access token without PII or sensitive claims.

    Returns (encoded_jwt, expires_in_seconds).
    """
    current = now if now is not None else datetime.now(tz=UTC)
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    exp = current + timedelta(seconds=expires_in)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org_id": str(org_id) if org_id is not None else None,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(current.timestamp()),
        "exp": int(exp.timestamp()),
    }
    encoded = jwt.encode(
        payload,
        settings.jwt_secret_value,
        algorithm=settings.JWT_ALGORITHM,
    )
    return encoded, expires_in


class InvalidTokenError(Exception):
    """Raised when a JWT fails signature, algorithm, expiry, issuer, audience, or claim checks."""

    def __init__(self, code: str = "INVALID_TOKEN", message: str = "Invalid access token.") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify and decode a JWT access token using an explicit algorithm allowlist."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_value,
            algorithms=[settings.JWT_ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={"require": ["sub", "type", "jti", "iss", "aud", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise InvalidTokenError(code="TOKEN_EXPIRED", message="Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError(code="INVALID_TOKEN", message="Invalid access token.") from exc

    if payload.get("type") != "access":
        raise InvalidTokenError(code="INVALID_TOKEN", message="Invalid token type.")

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        raw_org = payload.get("org_id")
        org_id = uuid.UUID(str(raw_org)) if raw_org is not None else None
        jti = str(payload["jti"])
        iat = datetime.fromtimestamp(int(payload["iat"]), tz=UTC)
        exp = datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
    except (ValueError, TypeError, KeyError) as exc:
        raise InvalidTokenError(code="INVALID_TOKEN", message="Malformed token claims.") from exc

    return AccessTokenClaims(
        user_id=user_id,
        org_id=org_id,
        jti=jti,
        issued_at=iat,
        expires_at=exp,
    )
