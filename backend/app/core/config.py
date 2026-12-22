"""Centralized, environment-driven application configuration using Pydantic Settings v2."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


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

    # Required connection string — no hardcoded default credentials.
    DATABASE_URL: SecretStr

    # Optional dedicated test database URL (never falls back to dev DB implicitly in tests).
    TEST_DATABASE_URL: SecretStr | None = None

    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)
    DB_CONNECT_TIMEOUT: int = Field(default=5, ge=1, le=60)

    CORS_ALLOWED_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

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
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("DATABASE_URL must not be empty.")
        parsed = urlsplit(raw)
        if not (parsed.scheme.startswith("postgresql+psycopg") or parsed.scheme == "postgresql"):
            raise ValueError(
                "DATABASE_URL must use a PostgreSQL psycopg 3 scheme "
                "(e.g., postgresql+psycopg://...)."
            )
        if not parsed.hostname or not parsed.path.lstrip("/"):
            raise ValueError("DATABASE_URL must include both a hostname and database name.")
        return SecretStr(raw)

    @field_validator("TEST_DATABASE_URL")
    @classmethod
    def validate_test_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        parsed = urlsplit(raw)
        if not (parsed.scheme.startswith("postgresql+psycopg") or parsed.scheme == "postgresql"):
            raise ValueError("TEST_DATABASE_URL must use a PostgreSQL scheme.")
        if not parsed.hostname or not parsed.path.lstrip("/"):
            raise ValueError("TEST_DATABASE_URL must include both a hostname and database name.")
        return SecretStr(raw)

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("CORS_ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
                    raise ValueError("CORS_ALLOWED_ORIGINS JSON value must be a list of strings.")
                return [item.strip() for item in parsed if item.strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ALLOWED_ORIGINS must be a comma-separated string or list.")

    @model_validator(mode="after")
    def enforce_environment_safety(self) -> Settings:
        if self.APP_ENV == "production" and self.DEBUG:
            raise ValueError("DEBUG must be false when APP_ENV is 'production'.")
        if self.APP_ENV == "production" and "*" in self.CORS_ALLOWED_ORIGINS:
            raise ValueError("Wildcard CORS origin '*' is forbidden when APP_ENV is 'production'.")
        return self

    @property
    def safe_database_target(self) -> str:
        """Credential-free host/port/database descriptor safe for logs."""
        return redact_database_url(self.DATABASE_URL.get_secret_value())

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def openapi_enabled(self) -> bool:
        return self.APP_ENV in {"development", "test", "staging"} or self.DEBUG


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from the environment."""
    return Settings()
