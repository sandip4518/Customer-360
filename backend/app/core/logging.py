"""Structured JSON logging with correlation ID propagation and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "database_url",
    "dsn",
)

_URL_CREDENTIALS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/\s:@]+):([^/\s@]+)@")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)


def redact_string(value: str) -> str:
    """Scrub embedded URL credentials and Bearer tokens from free-form log strings."""
    cleaned = _URL_CREDENTIALS_RE.sub(r"\1***:***@", value)
    return _BEARER_RE.sub(r"\1[REDACTED]", cleaned)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


_MAX_SANITIZE_DEPTH = 12


def _sanitize_value(key: str, value: Any, _depth: int = 0) -> Any:
    if _is_sensitive_key(key):
        return "[REDACTED]"
    if _depth >= _MAX_SANITIZE_DEPTH:
        return "[TRUNCATED_DEPTH]"
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, dict):
        return {k: _sanitize_value(str(k), v, _depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_value("", item, _depth + 1) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_value("", item, _depth + 1) for item in value)
    if isinstance(value, (set, frozenset)):
        return [_sanitize_value("", item, _depth + 1) for item in value]
    return value


class SensitiveDataFilter(logging.Filter):
    """Logging filter that scrubs credentials from messages and attaches request_id."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        if isinstance(record.msg, str):
            record.msg = redact_string(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_sanitize_value("", a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: _sanitize_value(str(k), v) for k, v in record.args.items()}
        return True


_STANDARD_LOG_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()) | {
    "message",
    "asctime",
    "request_id",
}


class JsonFormatter(logging.Formatter):
    """Format log records as single-line UTC JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
            "request_id": getattr(record, "request_id", None),
        }

        for key, value in record.__dict__.items():
            if key in _STANDARD_LOG_ATTRS or key.startswith("_"):
                continue
            payload[key] = _sanitize_value(key, value)

        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = redact_string(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(log_level: str = "INFO", app_env: str = "development") -> None:
    """Configure root logger with safe JSON output and no duplicate handlers."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.addFilter(SensitiveDataFilter())
    handler.setFormatter(JsonFormatter())

    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    # Keep uvicorn logs consistent and avoid leaking raw SQL parameters.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    if app_env == "production":
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
