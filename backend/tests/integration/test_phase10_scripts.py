"""Integration checks for Phase 10 operational scripts (maintenance.py & seed_demo.py)."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT / "scripts"))

import maintenance  # type: ignore[import-not-found]  # noqa: E402
import seed_demo  # type: ignore[import-not-found]  # noqa: E402


@pytest.mark.integration
def test_maintenance_purge_rate_limits_and_analyze(
    admin_engine: Engine,
    test_db_url: str,
    test_migration_db_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify purge-rate-limits removes expired rows only and analyze-tables succeeds."""
    from app.core.config import get_settings

    now = datetime.now(tz=UTC)
    expired_key = "0" * 64
    active_key = "1" * 64
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO rate_limit_buckets "
                "(bucket_key, policy_name, window_start, expires_at, hit_count) "
                "VALUES (:ek, 'login_ip', :ws, :exp_old, 3), "
                "(:ak, 'login_ip', :ws, :exp_new, 1)"
            ),
            {
                "ek": expired_key,
                "ak": active_key,
                "ws": now - timedelta(minutes=10),
                "exp_old": now - timedelta(seconds=10),
                "exp_new": now + timedelta(minutes=5),
            },
        )

    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", test_migration_db_url)
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    try:
        assert maintenance.main(["purge-rate-limits"]) == 0
        assert maintenance.main(["analyze-tables"]) == 0
    finally:
        get_settings.cache_clear()

    with admin_engine.begin() as conn:
        remaining = {
            row[0]
            for row in conn.execute(text("SELECT bucket_key FROM rate_limit_buckets")).fetchall()
        }
        conn.execute(
            text("DELETE FROM rate_limit_buckets WHERE bucket_key = :ak"), {"ak": active_key}
        )

    assert expired_key not in remaining
    assert active_key in remaining


@pytest.mark.integration
def test_seed_demo_is_idempotent_and_refuses_production_without_override(
    admin_engine: Engine,
    test_migration_db_url: str,
    test_db_url: str,
) -> None:
    """Verify seed_demo safety guard, synthetic row creation, and idempotency."""
    # Refuse APP_ENV=production without --allow-demo-seed.
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "production",
            "DATABASE_URL": test_db_url,
            "MIGRATION_DATABASE_URL": test_migration_db_url,
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-minimum-32-bytes-0123456789",
            "CORS_ALLOWED_ORIGINS": "https://app.example.com",
            "DEMO_OWNER_PASSWORD": "StrongDemoPassword123!",
        }
    )
    proc = subprocess.run(
        [sys.executable, str(BACKEND_ROOT / "scripts" / "seed_demo.py")],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "Refusing to seed" in proc.stderr

    try:
        # Seed into disposable test database and confirm idempotency on second run.
        summary_first = seed_demo.seed_demo_data(
            db_url=test_migration_db_url,
            org_name="Test Seed Org",
            org_slug="test-seed-demo-org",
            owner_email="seed-owner@demo.invalid",
            owner_password="StrongDemoPassword123!",
        )
        assert summary_first["customers"] == 24
        assert summary_first["orders"] >= 24
        assert summary_first["transactions"] >= summary_first["orders"]
        assert summary_first["segments"] == 2
        assert summary_first["campaigns"] == 2

        summary_second = seed_demo.seed_demo_data(
            db_url=test_migration_db_url,
            org_name="Test Seed Org",
            org_slug="test-seed-demo-org",
            owner_email="seed-owner@demo.invalid",
            owner_password="StrongDemoPassword123!",
        )
        assert summary_second == {"skipped": 1}
    finally:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE "
                    "audit_logs, ml_monitoring_events, customer_segment_members, "
                    "customer_segments, customer_predictions, ml_models, "
                    "customer_feedback, followups, interactions, "
                    "support_ticket_events, support_tickets, "
                    "campaign_events, campaign_audience_members, campaigns, "
                    "transactions, order_items, orders, "
                    "customer_merge_history, identity_match_reviews, "
                    "customer_identifiers, customers, "
                    "ingestion_records, ingestion_batches, source_systems, "
                    "organization_invitations, refresh_tokens, rate_limit_buckets, "
                    "user_roles, organization_memberships, users, organizations "
                    "CASCADE"
                )
            )
