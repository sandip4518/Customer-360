"""Centralized, environment-driven application configuration using Pydantic Settings v2."""

from __future__ import annotations

import ipaddress
import json
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
RateLimitBackend = Literal["postgres", "memory"]

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
DEFAULT_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_string_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
                raise ValueError(f"{field_name} JSON value must be a list of strings.")
            return [item.strip() for item in parsed if item.strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError(f"{field_name} must be a comma-separated string or list.")


def _validate_cors_origin(origin: str) -> str:
    if origin == "*":
        return origin
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid CORS origin '{origin}': must be an http:// or https:// origin.")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError(
            f"Invalid CORS origin '{origin}': origins must not include path, query, or fragment."
        )
    return origin.rstrip("/")


def redact_database_url(raw_url: str) -> str:
    """Return a credential-free description of a database URL (scheme://host:port/db)."""
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return "<invalid-database-url>"
    if not parsed.scheme:
        return "<invalid-database-url>"
    host = parsed.hostname or "<unknown-host>"
    port = f":{parsed.port}" if parsed.port else ""
    db_name = parsed.path.lstrip("/") or "<unknown-db>"
    return f"{parsed.scheme}://{host}{port}/{db_name}"


def _validate_postgres_url(raw: str, field_name: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    parsed = urlsplit(cleaned)
    if parsed.scheme in {"postgres", "postgresql"}:
        # Cloud providers (e.g. Render/Neon) emit postgres:// or postgresql://, which
        # default SQLAlchemy to psycopg2; normalize to psycopg 3 used by this app.
        cleaned = f"postgresql+psycopg://{cleaned.split('://', 1)[1]}"
        parsed = urlsplit(cleaned)
    if not parsed.scheme.startswith("postgresql+psycopg"):
        raise ValueError(
            f"{field_name} must use a PostgreSQL psycopg 3 scheme (e.g., postgresql+psycopg://...)."
        )
    if not parsed.hostname or not parsed.path.lstrip("/"):
        raise ValueError(f"{field_name} must include both a hostname and database name.")
    return cleaned


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        enable_decoding=False,
    )

    APP_NAME: str = Field(default="Customer 360", min_length=1, max_length=120)
    APP_ENV: AppEnv = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: LogLevel = "INFO"

    # Runtime connection string (non-superuser, non-bypassrls role for RLS enforcement).
    DATABASE_URL: SecretStr
    # Migration/admin connection string (used exclusively by Alembic/bootstrap scripts).
    MIGRATION_DATABASE_URL: SecretStr | None = None

    # Optional dedicated disposable test database URLs.
    TEST_DATABASE_URL: SecretStr | None = None
    TEST_MIGRATION_DATABASE_URL: SecretStr | None = None

    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)
    DB_CONNECT_TIMEOUT: int = Field(default=5, ge=1, le=60)

    CORS_ALLOWED_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    CORS_ALLOW_CREDENTIALS: bool = True

    # OpenAPI / Docs control (None => enabled in dev/test, disabled in staging/production).
    OPENAPI_ENABLED: bool | None = None

    # Security response headers (Phase 9 Stage 2 — SEC-002).
    # HSTS_ENABLED=None => enabled in production/staging, disabled in local HTTP dev/test.
    HSTS_ENABLED: bool | None = None
    HSTS_MAX_AGE_SECONDS: int = Field(default=31_536_000, ge=0, le=63_072_000)
    HSTS_INCLUDE_SUBDOMAINS: bool = True
    API_CONTENT_SECURITY_POLICY: str = Field(default=DEFAULT_API_CSP, min_length=1, max_length=1024)

    # Rate limiting & proxy trust (Phase 9 Stage 2 — SEC-001).
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_BACKEND: RateLimitBackend = "postgres"
    TRUST_PROXY_HEADERS: bool = False
    TRUSTED_PROXY_CIDRS: list[str] = Field(default_factory=list)
    RATE_LIMIT_LOGIN_IP_MAX: int = Field(default=20, ge=1, le=1000)
    RATE_LIMIT_LOGIN_ACCOUNT_MAX: int = Field(default=5, ge=1, le=500)
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    RATE_LIMIT_REGISTER_IP_MAX: int = Field(default=10, ge=1, le=500)
    RATE_LIMIT_REGISTER_WINDOW_SECONDS: int = Field(default=300, ge=1, le=3600)
    RATE_LIMIT_REFRESH_IP_MAX: int = Field(default=30, ge=1, le=1000)
    RATE_LIMIT_REFRESH_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    RATE_LIMIT_UPLOAD_MAX: int = Field(default=20, ge=1, le=500)
    RATE_LIMIT_UPLOAD_WINDOW_SECONDS: int = Field(default=300, ge=1, le=3600)

    # Authentication & Token Configuration (Phase 2).
    # Note: no hardcoded production secret; must be >= 32 bytes in production/staging.
    JWT_SECRET_KEY: SecretStr | None = None
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = Field(default="customer360-api", min_length=1, max_length=120)
    JWT_AUDIENCE: str = Field(default="customer360-client", min_length=1, max_length=120)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=120)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    INVITATION_EXPIRE_HOURS: int = Field(default=72, ge=1, le=720)
    EXPOSE_INVITATION_TOKEN_FOR_DEV: bool = False

    # Data Ingestion & Upload Limits (Phase 3 — initial configurable baselines).
    MAX_UPLOAD_SIZE_MB: int = Field(default=10, ge=1, le=100)
    MAX_UPLOAD_ROWS: int = Field(default=50_000, ge=1, le=500_000)
    INGESTION_CHUNK_SIZE: int = Field(default=1_000, ge=1, le=10_000)
    XLSX_MAX_UNCOMPRESSED_MB: int = Field(default=100, ge=1, le=500)
    XLSX_MAX_COMPRESSION_RATIO: float = Field(default=100.0, ge=1.0, le=500.0)
    XLSX_MAX_ENTRIES: int = Field(default=1_000, ge=10, le=50_000)
    INGESTION_STORAGE_DIR: str = Field(default="var/uploads", min_length=1, max_length=255)
    # Private local ML model artifact directory (Phase 7 Stage 5 — never publicly exposed).
    ML_ARTIFACTS_DIR: str = Field(default="var/ml_artifacts", min_length=1, max_length=255)
    # Phase 7 Stage 6 inference resource bounds (CPU / 8 GB RAM friendly defaults).
    ML_INFERENCE_MAX_BATCH_SIZE: int = Field(default=100, ge=1, le=500)
    ML_MODEL_CACHE_MAX_ITEMS: int = Field(default=4, ge=0, le=32)
    ML_OBSERVATION_WINDOW_DAYS: int = Field(default=365, ge=1, le=1825)

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'.")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            raise ValueError("API_V1_PREFIX must not end with '/'.")
        return cleaned

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        return SecretStr(_validate_postgres_url(value.get_secret_value(), "DATABASE_URL"))

    @field_validator("MIGRATION_DATABASE_URL", "TEST_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL")
    @classmethod
    def validate_optional_postgres_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        return SecretStr(_validate_postgres_url(raw, "optional DATABASE_URL"))

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"JWT_ALGORITHM must be one of {sorted(ALLOWED_JWT_ALGORITHMS)}; got '{cleaned}'."
            )
        return cleaned

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("CORS_ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        items = _parse_string_list(value, "CORS_ALLOWED_ORIGINS")
        return [_validate_cors_origin(item) for item in items]

    @field_validator("TRUSTED_PROXY_CIDRS", mode="before")
    @classmethod
    def parse_trusted_proxy_cidrs(cls, value: Any) -> list[str]:
        items = _parse_string_list(value, "TRUSTED_PROXY_CIDRS")
        validated: list[str] = []
        for item in items:
            try:
                net = ipaddress.ip_network(item, strict=False)
            except ValueError as exc:
                raise ValueError(f"Invalid CIDR entry in TRUSTED_PROXY_CIDRS: '{item}'.") from exc
            validated.append(str(net))
        return validated

    @model_validator(mode="after")
    def enforce_environment_safety(self) -> Settings:
        if self.CORS_ALLOW_CREDENTIALS and "*" in self.CORS_ALLOWED_ORIGINS:
            raise ValueError(
                "Wildcard CORS origin '*' cannot be combined with CORS_ALLOW_CREDENTIALS=true."
            )
        if self.TRUST_PROXY_HEADERS and not self.TRUSTED_PROXY_CIDRS:
            raise ValueError(
                "TRUSTED_PROXY_CIDRS must be explicitly configured when TRUST_PROXY_HEADERS=true."
            )
        if self.APP_ENV == "production" and self.OPENAPI_ENABLED is True:
            raise ValueError("OPENAPI_ENABLED must be false when APP_ENV is 'production'.")
        if self.APP_ENV in {"production", "staging"}:
            if self.DEBUG:
                raise ValueError(f"DEBUG must be false when APP_ENV is '{self.APP_ENV}'.")
            if "*" in self.CORS_ALLOWED_ORIGINS:
                raise ValueError(
                    f"Wildcard CORS origin '*' is forbidden when APP_ENV is '{self.APP_ENV}'."
                )
            if not self.CORS_ALLOWED_ORIGINS:
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS must declare explicit origins when APP_ENV is "
                    f"'{self.APP_ENV}'."
                )
            if self.JWT_SECRET_KEY is None or len(self.JWT_SECRET_KEY.get_secret_value()) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be set and at least 32 characters in staging/production."
                )
            if self.EXPOSE_INVITATION_TOKEN_FOR_DEV:
                raise ValueError(
                    "EXPOSE_INVITATION_TOKEN_FOR_DEV must be false in staging/production."
                )
            if not self.RATE_LIMIT_ENABLED:
                raise ValueError(
                    f"RATE_LIMIT_ENABLED must be true when APP_ENV is '{self.APP_ENV}'."
                )
            if self.RATE_LIMIT_BACKEND != "postgres":
                raise ValueError(
                    "RATE_LIMIT_BACKEND must be 'postgres' in staging/production; "
                    "process-local in-memory limiting is not safe for multi-worker deployments."
                )
        elif (
            self.JWT_SECRET_KEY is not None
            and len(self.JWT_SECRET_KEY.get_secret_value().strip()) < 32
        ):
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters when provided.")
        return self

    @property
    def trusted_proxy_networks(self) -> tuple[IPNetwork, ...]:
        """Parsed CIDR networks authorized to supply `X-Forwarded-For`."""
        return tuple(ipaddress.ip_network(cidr, strict=False) for cidr in self.TRUSTED_PROXY_CIDRS)

    @property
    def safe_database_target(self) -> str:
        """Credential-free host/port/database descriptor safe for logs."""
        return redact_database_url(self.DATABASE_URL.get_secret_value())

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def openapi_enabled(self) -> bool:
        if self.APP_ENV == "production":
            return False
        if self.OPENAPI_ENABLED is not None:
            return self.OPENAPI_ENABLED
        return self.APP_ENV in {"development", "test"}

    @property
    def effective_hsts_enabled(self) -> bool:
        if self.HSTS_ENABLED is not None:
            return self.HSTS_ENABLED
        return self.APP_ENV in {"production", "staging"}

    @property
    def hsts_header_value(self) -> str | None:
        if not self.effective_hsts_enabled or self.HSTS_MAX_AGE_SECONDS <= 0:
            return None
        value = f"max-age={self.HSTS_MAX_AGE_SECONDS}"
        if self.HSTS_INCLUDE_SUBDOMAINS:
            value = f"{value}; includeSubDomains"
        return value

    @property
    def jwt_secret_value(self) -> str:
        """Return configured JWT secret or raise loudly if auth is invoked without one."""
        if self.JWT_SECRET_KEY is None:
            raise RuntimeError("JWT_SECRET_KEY is not configured.")
        return self.JWT_SECRET_KEY.get_secret_value()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from the environment."""
    return Settings()
