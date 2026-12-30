"""Global pre-auth operational table for PostgreSQL-backed atomic rate limiting."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RateLimitBucket(Base):
    """Stores keyed HMAC digests and fixed-window hit counts (zero plaintext IPs or emails).

    Intentionally global (no forced RLS) because auth rate limiting runs before tenant
    resolution; mirrors `refresh_tokens` and `users`.
    """

    __tablename__ = "rate_limit_buckets"
    __table_args__ = (
        CheckConstraint("hit_count >= 1", name="hit_count_positive"),
        CheckConstraint("expires_at > window_start", name="window_bounds_valid"),
        Index("idx_rate_limit_buckets_expires_at", "expires_at"),
    )

    bucket_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    policy_name: Mapped[str] = mapped_column(String(64), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False)
