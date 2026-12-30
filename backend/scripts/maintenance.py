"""Operational maintenance CLI for Customer 360 (Phase 10).

Subcommands:
    purge-rate-limits   Delete expired rows from ``rate_limit_buckets`` using runtime DB URL.
    analyze-tables      Run PostgreSQL ``ANALYZE`` on core analytics/RLS tables to prevent
                        stale planner statistics (requires table-owner / MIGRATION_DATABASE_URL).
    purge-retention     Dry-run by default; with ``--execute``, deletes refresh tokens expired
                        more than 7 days ago and anonymizes structured PII on inactive/archived
                        customers past each organization's ``retention_days`` threshold.

Usage examples:
    python scripts/maintenance.py purge-rate-limits
    python scripts/maintenance.py analyze-tables
    python scripts/maintenance.py purge-retention
    python scripts/maintenance.py purge-retention --execute
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import purge_expired_rate_limit_buckets  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.models.identity import Organization, RefreshToken  # noqa: E402
from app.services.audit import record_audit_event  # noqa: E402
from app.services.privacy_service import scrub_customer_structured_pii  # noqa: E402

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


def run_purge_retention(
    *,
    admin_url: str,
    execute: bool = False,
    token_grace_days: int = 7,
    now: datetime | None = None,
) -> dict[str, int]:
    """Identify or apply retention-policy cleanup (dry-run unless ``execute=True``)."""
    current = now if now is not None else datetime.now(tz=UTC)
    token_cutoff = current - timedelta(days=max(1, token_grace_days))
    engine = create_engine(admin_url, pool_pre_ping=True, future=True)
    try:
        with Session(engine) as session, session.begin():
            token_count_stmt = select(func.count(RefreshToken.id)).where(
                RefreshToken.expires_at < token_cutoff
            )
            expired_tokens = int(session.execute(token_count_stmt).scalar_one() or 0)
            deleted_tokens = 0
            if execute and expired_tokens > 0:
                res = session.execute(
                    delete(RefreshToken).where(RefreshToken.expires_at < token_cutoff)
                )
                deleted_tokens = int(res.rowcount or 0) if isinstance(res, CursorResult) else 0

            orgs = (
                session.execute(
                    select(Organization).where(Organization.retention_days.is_not(None))
                )
                .scalars()
                .all()
            )
            candidate_customers = 0
            anonymized_customers = 0
            for org in orgs:
                if org.retention_days is None:
                    continue
                cust_cutoff = current - timedelta(days=org.retention_days)
                stale_stmt = (
                    select(Customer)
                    .where(
                        Customer.organization_id == org.id,
                        Customer.lifecycle_status.in_(("inactive", "archived")),
                        func.greatest(
                            func.coalesce(Customer.last_activity_at, Customer.first_seen_at),
                            Customer.updated_at,
                        )
                        < cust_cutoff,
                    )
                    .order_by(Customer.id.asc())
                )
                if execute:
                    stale_stmt = stale_stmt.with_for_update()
                stale_customers = session.execute(stale_stmt).scalars().all()
                candidate_customers += len(stale_customers)
                if execute:
                    for cust in stale_customers:
                        token, ident_count = scrub_customer_structured_pii(
                            session,
                            organization_id=org.id,
                            customer=cust,
                            now=current,
                        )
                        record_audit_event(
                            session,
                            organization_id=org.id,
                            actor_user_id=None,
                            action="customer.retention_anonymized",
                            resource_type="customer",
                            resource_id=cust.id,
                            metadata={
                                "retention_days": org.retention_days,
                                "anonymization_token": token,
                                "identifiers_anonymized": ident_count,
                            },
                        )
                        anonymized_customers += 1

        return {
            "dry_run": 0 if execute else 1,
            "expired_refresh_tokens_found": expired_tokens,
            "expired_refresh_tokens_deleted": deleted_tokens,
            "orgs_with_retention_policy": len(orgs),
            "stale_customers_found": candidate_customers,
            "stale_customers_anonymized": anonymized_customers,
        }
    finally:
        engine.dispose()


def cmd_purge_retention(*, execute: bool, token_grace_days: int) -> int:
    settings = get_settings()
    if settings.MIGRATION_DATABASE_URL is None:
        print(
            "Error: MIGRATION_DATABASE_URL must be set to run retention cleanup.",
            file=sys.stderr,
        )
        return 1
    summary = run_purge_retention(
        admin_url=settings.MIGRATION_DATABASE_URL.get_secret_value(),
        execute=execute,
        token_grace_days=token_grace_days,
    )
    mode = "EXECUTE" if execute else "DRY-RUN"
    print(f"Retention cleanup ({mode}): {summary}")
    return 0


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
    retention_parser = subparsers.add_parser(
        "purge-retention",
        help="Clean up expired refresh tokens & stale customers per org retention_days",
    )
    retention_parser.add_argument(
        "--execute",
        action="store_true",
        help="Apply changes (omit for read-only dry-run report).",
    )
    retention_parser.add_argument(
        "--token-grace-days",
        type=int,
        default=7,
        help="Keep expired refresh tokens this many days past expiry before deletion.",
    )
    args = parser.parse_args(argv)
    if args.command == "purge-rate-limits":
        return cmd_purge_rate_limits()
    if args.command == "analyze-tables":
        return cmd_analyze_tables()
    if args.command == "purge-retention":
        return cmd_purge_retention(
            execute=bool(args.execute),
            token_grace_days=int(args.token_grace_days),
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
