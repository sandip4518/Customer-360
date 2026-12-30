"""Operational maintenance CLI for Customer 360 (Phase 10).

Subcommands:
    purge-rate-limits   Delete expired rows from ``rate_limit_buckets`` using runtime DB URL.
    analyze-tables      Run PostgreSQL ``ANALYZE`` on core analytics/RLS tables to prevent
                        stale planner statistics (requires table-owner / MIGRATION_DATABASE_URL).

Usage examples:
    python scripts/maintenance.py purge-rate-limits
    python scripts/maintenance.py analyze-tables
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import purge_expired_rate_limit_buckets  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402

# Fixed allowlist of core tables for ANALYZE (never accepts arbitrary SQL identifiers).
_ANALYZE_TABLES: tuple[str, ...] = (
    "customers",
    "customer_identifiers",
    "customer_merge_history",
    "orders",
    "order_items",
    "transactions",
    "ingestion_batches",
    "ingestion_records",
    "customer_segments",
    "customer_segment_members",
    "customer_predictions",
    "ml_monitoring_events",
    "interactions",
    "followups",
    "customer_feedback",
    "support_tickets",
    "support_ticket_events",
    "campaigns",
    "campaign_audience_members",
    "campaign_events",
    "audit_logs",
    "rate_limit_buckets",
)


def cmd_purge_rate_limits() -> int:
    settings = get_settings()
    engine = create_db_engine(settings)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as session, session.begin():
            deleted = purge_expired_rate_limit_buckets(session)
        print(f"Purged {deleted} expired rate-limit bucket(s).")
        return 0
    finally:
        engine.dispose()


def cmd_analyze_tables() -> int:
    settings = get_settings()
    if settings.MIGRATION_DATABASE_URL is None:
        print(
            "Error: MIGRATION_DATABASE_URL must be set to run ANALYZE on tenant tables.",
            file=sys.stderr,
        )
        return 1
    engine = create_engine(
        settings.MIGRATION_DATABASE_URL.get_secret_value(),
        pool_pre_ping=True,
        future=True,
    )
    try:
        with engine.begin() as conn:
            for table in _ANALYZE_TABLES:
                conn.execute(text(f"ANALYZE {table}"))
        print(f"Analyzed {len(_ANALYZE_TABLES)} core table(s).")
        return 0
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Customer 360 maintenance CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "purge-rate-limits",
        help="Delete expired rows from rate_limit_buckets",
    )
    subparsers.add_parser(
        "analyze-tables",
        help="Run ANALYZE on core Customer 360 tables (requires MIGRATION_DATABASE_URL)",
    )
    args = parser.parse_args(argv)
    if args.command == "purge-rate-limits":
        return cmd_purge_rate_limits()
    if args.command == "analyze-tables":
        return cmd_analyze_tables()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
