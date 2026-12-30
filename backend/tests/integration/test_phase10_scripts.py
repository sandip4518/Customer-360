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


@pytest.mark.integration
def test_maintenance_purge_retention_dry_run_and_execute(
    admin_engine: Engine,
    test_migration_db_url: str,
) -> None:
    """Verify dry-run safety, stale customer anonymization, and dead refresh-token cleanup."""
    import uuid

    now = datetime.now(tz=UTC)
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    stale_cust_id = uuid.uuid4()
    active_cust_id = uuid.uuid4()
    ident_id = uuid.uuid4()
    old_tok_id = uuid.uuid4()
    fresh_tok_id = uuid.uuid4()
    old_ts = now - timedelta(days=120)
    try:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, retention_days) "
                    "VALUES (:id, 'Retention Org', 'retention-org', 90)"
                ),
                {"id": org_id},
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email, full_name, password_hash) "
                    "VALUES (:id, 'ret@demo.invalid', 'Retention User', 'dummy-hash')"
                ),
                {"id": user_id},
            )
            conn.execute(
                text(
                    "INSERT INTO refresh_tokens "
                    "(id, user_id, token_hash, token_family_id, expires_at) VALUES "
                    "(:old_id, :uid, :old_h, :fam1, :old_exp), "
                    "(:new_id, :uid, :new_h, :fam2, :new_exp)"
                ),
                {
                    "old_id": old_tok_id,
                    "new_id": fresh_tok_id,
                    "uid": user_id,
                    "old_h": "a" * 64,
                    "new_h": "b" * 64,
                    "fam1": uuid.uuid4(),
                    "fam2": uuid.uuid4(),
                    "old_exp": now - timedelta(days=10),
                    "new_exp": now + timedelta(days=2),
                },
            )
            conn.execute(
                text(
                    "INSERT INTO customers "
                    "(id, organization_id, full_name, primary_email, lifecycle_status, "
                    "first_seen_at, last_activity_at, created_at, updated_at) VALUES "
                    "(:sid, :oid, 'Old Inactive', 'old.pii@demo.invalid', 'inactive', "
                    ":old_ts, :old_ts, :old_ts, :old_ts), "
                    "(:aid, :oid, 'Still Active', 'active@demo.invalid', 'active', "
                    ":old_ts, :old_ts, :old_ts, :old_ts)"
                ),
                {"sid": stale_cust_id, "aid": active_cust_id, "oid": org_id, "old_ts": old_ts},
            )
            conn.execute(
                text(
                    "INSERT INTO customer_identifiers "
                    "(id, organization_id, customer_id, identifier_type, raw_value, "
                    "normalized_value, is_verified, match_method, match_confidence) "
                    "VALUES (:iid, :oid, :sid, 'email', 'old.pii@demo.invalid', "
                    "'old.pii@demo.invalid', true, 'normalized_email', 1.0000)"
                ),
                {"iid": ident_id, "oid": org_id, "sid": stale_cust_id},
            )

        dry = maintenance.run_purge_retention(
            admin_url=test_migration_db_url, execute=False, now=now
        )
        assert dry["dry_run"] == 1
        assert dry["expired_refresh_tokens_found"] == 1
        assert dry["expired_refresh_tokens_deleted"] == 0
        assert dry["stale_customers_found"] == 1
        assert dry["stale_customers_anonymized"] == 0

        applied = maintenance.run_purge_retention(
            admin_url=test_migration_db_url, execute=True, now=now
        )
        assert applied["dry_run"] == 0
        assert applied["expired_refresh_tokens_deleted"] == 1
        assert applied["stale_customers_anonymized"] == 1

        with admin_engine.connect() as conn:
            tok_ids = {
                row[0] for row in conn.execute(text("SELECT id FROM refresh_tokens")).fetchall()
            }
            stale_row = conn.execute(
                text("SELECT lifecycle_status, primary_email FROM customers WHERE id = :id"),
                {"id": stale_cust_id},
            ).one()
            active_row = conn.execute(
                text("SELECT lifecycle_status, primary_email FROM customers WHERE id = :id"),
                {"id": active_cust_id},
            ).one()
            ident_val = conn.execute(
                text("SELECT raw_value FROM customer_identifiers WHERE id = :id"),
                {"id": ident_id},
            ).scalar_one()
            audit_rows = conn.execute(
                text(
                    "SELECT action, metadata_json::text FROM audit_logs "
                    "WHERE organization_id = :oid"
                ),
                {"oid": org_id},
            ).fetchall()

        assert tok_ids == {fresh_tok_id}
        assert stale_row[0] == "anonymized"
        assert stale_row[1] is None
        assert active_row[0] == "active"
        assert active_row[1] == "active@demo.invalid"
        assert str(ident_val).startswith("[ANONYMIZED:anon-")
        assert len(audit_rows) == 1
        assert audit_rows[0][0] == "customer.retention_anonymized"
        assert "old.pii@demo.invalid" not in audit_rows[0][1]
    finally:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, customer_identifiers, customers, "
                    "refresh_tokens, users, organizations CASCADE"
                )
            )
