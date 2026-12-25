"""Reusable UTC point-in-time temporal windows and leakage-free event filters."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta


def require_utc(ts: datetime, name: str) -> datetime:
    """Validate that a timestamp is timezone-aware (reject naive datetimes loudly)."""
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware (UTC).")
    return ts


@dataclass(frozen=True, slots=True)
class TemporalWindow:
    """Immutable, validated observation and optional future target window around cutoff T0.

    Invariants:
    - All timestamps are timezone-aware (UTC).
    - Observation window: `[observation_start, observation_end]` with `observation_end <= T0`.
    - Target window (when supervised): `[target_start, target_end]` strictly `(T0, T0 + H]`.
    - Zero overlap between observation and target windows.
    """

    cutoff: datetime
    observation_start: datetime
    observation_end: datetime
    target_start: datetime | None = None
    target_end: datetime | None = None
    horizon_days: int | None = None

    def __post_init__(self) -> None:
        require_utc(self.cutoff, "cutoff")
        require_utc(self.observation_start, "observation_start")
        require_utc(self.observation_end, "observation_end")

        if self.observation_start > self.observation_end:
            raise ValueError("observation_start must be <= observation_end.")
        if self.observation_end > self.cutoff:
            raise ValueError("Temporal leakage detected: observation_end must be <= cutoff T0.")

        if self.target_start is not None or self.target_end is not None:
            if self.target_start is None or self.target_end is None:
                raise ValueError("Both target_start and target_end must be provided together.")
            require_utc(self.target_start, "target_start")
            require_utc(self.target_end, "target_end")
            if self.target_start <= self.cutoff:
                raise ValueError(
                    "Temporal leakage detected: target_start must be strictly > cutoff T0."
                )
            if self.target_start > self.target_end:
                raise ValueError("target_start must be <= target_end.")
            if self.observation_end >= self.target_start:
                raise ValueError(
                    "Temporal leakage detected: observation window overlaps target window."
                )
        if self.horizon_days is not None and self.horizon_days <= 0:
            raise ValueError("horizon_days must be positive.")

    @classmethod
    def for_observation(
        cls,
        *,
        cutoff: datetime,
        lookback_days: int,
    ) -> TemporalWindow:
        """Build an unsupervised observation window `[T0 - lookback_days, T0]`."""
        require_utc(cutoff, "cutoff")
        if lookback_days <= 0:
            raise ValueError("lookback_days must be positive.")
        return cls(
            cutoff=cutoff,
            observation_start=cutoff - timedelta(days=lookback_days),
            observation_end=cutoff,
        )

    @classmethod
    def for_supervised(
        cls,
        *,
        cutoff: datetime,
        lookback_days: int,
        horizon_days: int,
    ) -> TemporalWindow:
        """Build non-overlapping observation `[T0 - lookback, T0]` and target `(T0, T0 + H]`."""
        require_utc(cutoff, "cutoff")
        if lookback_days <= 0:
            raise ValueError("lookback_days must be positive.")
        if horizon_days <= 0:
            raise ValueError("horizon_days must be positive.")
        return cls(
            cutoff=cutoff,
            observation_start=cutoff - timedelta(days=lookback_days),
            observation_end=cutoff,
            target_start=cutoff + timedelta(microseconds=1),
            target_end=cutoff + timedelta(days=horizon_days),
            horizon_days=horizon_days,
        )

    def in_observation(self, event_ts: datetime) -> bool:
        """Return True iff `observation_start <= event_ts <= observation_end <= T0`."""
        require_utc(event_ts, "event_ts")
        return self.observation_start <= event_ts <= self.observation_end

    def is_historical(self, event_ts: datetime) -> bool:
        """Return True iff `event_ts <= T0` (for all-time history features like tenure)."""
        require_utc(event_ts, "event_ts")
        return event_ts <= self.cutoff

    def in_target(self, event_ts: datetime) -> bool:
        """Return True iff `T0 < event_ts <= target_end` (strict future target window)."""
        if self.target_start is None or self.target_end is None:
            raise ValueError("TemporalWindow has no target window configured.")
        require_utc(event_ts, "event_ts")
        return self.cutoff < event_ts <= self.target_end


def filter_observation_events[T](
    events: Iterable[T],
    *,
    timestamp_getter: Callable[[T], datetime],
    window: TemporalWindow,
) -> list[T]:
    """Return events strictly within `[observation_start, observation_end]`."""
    return [ev for ev in events if window.in_observation(timestamp_getter(ev))]


def filter_historical_events[T](
    events: Iterable[T],
    *,
    timestamp_getter: Callable[[T], datetime],
    window: TemporalWindow,
) -> list[T]:
    """Return all events with `timestamp <= cutoff T0`."""
    return [ev for ev in events if window.is_historical(timestamp_getter(ev))]


def filter_target_events[T](
    events: Iterable[T],
    *,
    timestamp_getter: Callable[[T], datetime],
    window: TemporalWindow,
) -> list[T]:
    """Return events strictly in the future outcome window `(T0, target_end]`."""
    return [ev for ev in events if window.in_target(timestamp_getter(ev))]


def build_rolling_cutoffs(
    *,
    earliest_cutoff: datetime,
    latest_cutoff: datetime,
    step_days: int,
) -> tuple[datetime, ...]:
    """Generate deterministic ascending UTC observation cutoffs."""
    require_utc(earliest_cutoff, "earliest_cutoff")
    require_utc(latest_cutoff, "latest_cutoff")
    if step_days <= 0:
        raise ValueError("step_days must be positive.")
    if earliest_cutoff > latest_cutoff:
        raise ValueError("earliest_cutoff must be <= latest_cutoff.")
    cutoffs: list[datetime] = []
    cur = earliest_cutoff
    while cur <= latest_cutoff:
        cutoffs.append(cur)
        cur = cur + timedelta(days=step_days)
    return tuple(cutoffs)
