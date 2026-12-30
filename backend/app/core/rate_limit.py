"""Shared rate-limiting primitives, proxy-safe client IP resolution, and PostgreSQL backend.

Design choices (Phase 9 Stage 2 — SEC-001):
- Production and staging require `PostgresRateLimiter` (`rate_limit_buckets` table) so limits
  remain consistent across multiple workers and horizontally scaled instances without adding
  Redis or other external infrastructure.
- Bucket keys are keyed HMAC-SHA256 digests (`JWT_SECRET_KEY` when configured; SHA-256 fallback
  only in secretless local/unit test runs) so raw IP addresses and emails are never persisted.
- Each PostgreSQL counter update runs inside its own short committed transaction using a single
  atomic `INSERT ... ON CONFLICT (bucket_key) DO UPDATE ... RETURNING` statement so concurrent
  requests cannot bypass limits and rejected requests (e.g., 401/413/422) still count.
- `InMemoryRateLimiter` is strictly process-local and permitted only in development/test.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import Request
from sqlalchemy import CursorResult, delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.exceptions import DatabaseUnavailableError, RateLimitExceededError
from app.models.rate_limit import RateLimitBucket

logger = logging.getLogger("app.security.rate_limit")

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome of a single fixed-window rate-limit check."""

    allowed: bool
    count: int
    limit: int
    retry_after_seconds: int
    reset_at: datetime


class RateLimiter(Protocol):
    """Protocol implemented by PostgreSQL and process-local in-memory rate limiters."""

    def check(
        self,
        *,
        policy_name: str,
        identifier: str,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> RateLimitDecision: ...


def make_bucket_key(policy_name: str, identifier: str, secret: str | None) -> str:
    """Return a 64-char hex digest so raw IP addresses and emails are never stored."""
    payload = f"{policy_name}:{identifier}".encode()
    if secret:
        return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hashlib.sha256(payload).hexdigest()


def _parse_ip(raw: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(raw.strip())
    except ValueError:
        return None


def _is_trusted_proxy(addr: IPAddress, trusted_networks: tuple[IPNetwork, ...]) -> bool:
    return any(addr in network for network in trusted_networks)


def resolve_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP safely without trusting spoofable headers from untrusted peers.

    `X-Forwarded-For` is inspected ONLY when `TRUST_PROXY_HEADERS=True` AND the direct socket
    peer matches `TRUSTED_PROXY_CIDRS`. When trusted, the header is walked right-to-left,
    skipping known trusted proxy hops, so attacker-prepended entries cannot bypass limits.
    """
    peer_host = request.client.host if request.client is not None else ""
    if not settings.TRUST_PROXY_HEADERS:
        return peer_host or "unknown"

    peer_ip = _parse_ip(peer_host)
    trusted_networks = settings.trusted_proxy_networks
    if peer_ip is None or not trusted_networks or not _is_trusted_proxy(peer_ip, trusted_networks):
        return peer_host or "unknown"

    forwarded_for = request.headers.get("X-Forwarded-For")
    if not forwarded_for:
        return str(peer_ip)

    hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    for raw_hop in reversed(hops):
        hop_ip = _parse_ip(raw_hop)
        if hop_ip is None:
            # Stop on malformed hop rather than walking into attacker-controlled prefix.
            return str(peer_ip)
        if not _is_trusted_proxy(hop_ip, trusted_networks):
            return str(hop_ip)

    return str(peer_ip)


class InMemoryRateLimiter:
    """Thread-safe process-local fixed-window rate limiter (development/test ONLY).

    Warning: state lives in a single Python process and is NOT shared across multiple
    Uvicorn workers or container replicas. Forbidden in staging and production settings.
    """

    def __init__(self, *, secret_getter: Callable[[], str | None] = lambda: None) -> None:
        self._secret_getter = secret_getter
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[datetime, int]] = {}

    def check(
        self,
        *,
        policy_name: str,
        identifier: str,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> RateLimitDecision:
        current = now if now is not None else datetime.now(tz=UTC)
        new_expiry = current + timedelta(seconds=window_seconds)
        key = make_bucket_key(policy_name, identifier, self._secret_getter())

        with self._lock:
            existing = self._buckets.get(key)
            if existing is None or existing[0] <= current:
                count = 1
                expires_at = new_expiry
            else:
                expires_at = existing[0]
                count = existing[1] + 1
            self._buckets[key] = (expires_at, count)

        remaining_seconds = (expires_at - current).total_seconds()
        retry_after = max(1, math.ceil(remaining_seconds))
        return RateLimitDecision(
            allowed=count <= limit,
            count=count,
            limit=limit,
            retry_after_seconds=retry_after,
            reset_at=expires_at,
        )

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


_ATOMIC_UPSERT_SQL = text(
    """
    INSERT INTO rate_limit_buckets (bucket_key, policy_name, window_start, expires_at, hit_count)
    VALUES (:bucket_key, :policy_name, :now, :new_expires_at, 1)
    ON CONFLICT (bucket_key) DO UPDATE SET
        policy_name = EXCLUDED.policy_name,
        window_start = CASE
            WHEN rate_limit_buckets.expires_at <= :now THEN :now
            ELSE rate_limit_buckets.window_start
        END,
        expires_at = CASE
            WHEN rate_limit_buckets.expires_at <= :now THEN :new_expires_at
            ELSE rate_limit_buckets.expires_at
        END,
        hit_count = CASE
            WHEN rate_limit_buckets.expires_at <= :now THEN 1
            ELSE rate_limit_buckets.hit_count + 1
        END
    RETURNING hit_count, expires_at
    """
)


class PostgresRateLimiter:
    """Atomic, multi-worker/multi-instance safe rate limiter backed by PostgreSQL."""

    def __init__(
        self,
        *,
        session_factory_getter: Callable[[], sessionmaker[Session]],
        secret_getter: Callable[[], str | None] = lambda: None,
    ) -> None:
        self._session_factory_getter = session_factory_getter
        self._secret_getter = secret_getter

    def check(
        self,
        *,
        policy_name: str,
        identifier: str,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> RateLimitDecision:
        current = now if now is not None else datetime.now(tz=UTC)
        new_expiry = current + timedelta(seconds=window_seconds)
        key = make_bucket_key(policy_name, identifier, self._secret_getter())

        session_factory = self._session_factory_getter()
        try:
            with session_factory() as session, session.begin():
                row = session.execute(
                    _ATOMIC_UPSERT_SQL,
                    {
                        "bucket_key": key,
                        "policy_name": policy_name,
                        "now": current,
                        "new_expires_at": new_expiry,
                    },
                ).one()
                count = int(row[0])
                expires_at: datetime = row[1]
        except SQLAlchemyError as exc:
            logger.error(
                "Rate-limit database operation failed",
                extra={"policy_name": policy_name, "error_type": type(exc).__name__},
            )
            # Fail closed so a DB outage never silently disables brute-force protections.
            raise DatabaseUnavailableError(
                message="Service is temporarily unavailable. Please try again later."
            ) from exc

        remaining_seconds = (expires_at - current).total_seconds()
        retry_after = max(1, math.ceil(remaining_seconds))
        return RateLimitDecision(
            allowed=count <= limit,
            count=count,
            limit=limit,
            retry_after_seconds=retry_after,
            reset_at=expires_at,
        )


def purge_expired_rate_limit_buckets(
    session: Session,
    *,
    now: datetime | None = None,
) -> int:
    """Delete expired rate-limit rows for scheduled operational housekeeping."""
    cutoff = now if now is not None else datetime.now(tz=UTC)
    result = session.execute(delete(RateLimitBucket).where(RateLimitBucket.expires_at <= cutoff))
    return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0


def enforce_rate_limit(
    request: Request,
    *,
    settings: Settings,
    policy_name: str,
    identifier: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Check and enforce a rate-limit policy; raise HTTP 429 with `Retry-After` if exceeded."""
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter: RateLimiter = request.app.state.rate_limiter
    decision = limiter.check(
        policy_name=policy_name,
        identifier=identifier,
        limit=limit,
        window_seconds=window_seconds,
    )
    if not decision.allowed:
        logger.warning(
            "Rate limit exceeded",
            extra={
                "policy_name": policy_name,
                "limit": decision.limit,
                "retry_after_seconds": decision.retry_after_seconds,
            },
        )
        raise RateLimitExceededError(retry_after_seconds=decision.retry_after_seconds)
