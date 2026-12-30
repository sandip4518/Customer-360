"""Unit tests for centralized Pydantic Settings configuration."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings, redact_database_url


@pytest.mark.unit
def test_valid_settings_load_and_normalize(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL="postgresql+psycopg://alice:supersecret@localhost:5433/customer360",
        LOG_LEVEL="debug",
        CORS_ALLOWED_ORIGINS="http://localhost:5173, http://127.0.0.1:5173",
    )
    assert settings.APP_NAME == "Customer 360"
    assert settings.APP_ENV == "development"
    assert settings.LOG_LEVEL == "DEBUG"
    assert settings.CORS_ALLOWED_ORIGINS == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert settings.openapi_enabled is True


@pytest.mark.unit
def test_cors_accepts_json_list_string() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL="postgresql+psycopg://alice:secret@localhost:5433/customer360",
        CORS_ALLOWED_ORIGINS='["https://app.example.com","https://admin.example.com"]',
    )
    assert settings.CORS_ALLOWED_ORIGINS == ["https://app.example.com", "https://admin.example.com"]


@pytest.mark.unit
def test_missing_database_url_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "sqlite:///local.db",
        "mysql://user:pass@localhost/db",
        "postgresql+psycopg://",
        "postgresql+psycopg://localhost/",
    ],
)
def test_invalid_database_url_rejected(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_URL=bad_url)  # type: ignore[call-arg]


@pytest.mark.unit
def test_invalid_api_prefix_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL="postgresql+psycopg://u:p@localhost:5433/db",
            API_V1_PREFIX="api/v1",
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL="postgresql+psycopg://u:p@localhost:5433/db",
            API_V1_PREFIX="/api/v1/",
        )


@pytest.mark.unit
def test_production_rejects_debug_and_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="production",
            DEBUG=True,
            DATABASE_URL="postgresql+psycopg://u:p@db:5432/prod",
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="production",
            DEBUG=False,
            CORS_ALLOWED_ORIGINS=["*"],
            DATABASE_URL="postgresql+psycopg://u:p@db:5432/prod",
        )


@pytest.mark.unit
def test_secrets_are_redacted_in_repr_and_safe_target() -> None:
    secret_pw = "ULTRA_SECRET_PASSWORD_12345"
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL=f"postgresql+psycopg://dbadmin:{secret_pw}@localhost:5433/customer360",
    )
    assert secret_pw not in repr(settings)
    assert "dbadmin" not in settings.safe_database_target
    assert secret_pw not in settings.safe_database_target
    assert settings.safe_database_target == "postgresql+psycopg://localhost:5433/customer360"
    assert redact_database_url("not-a-url") == "<invalid-database-url>"
