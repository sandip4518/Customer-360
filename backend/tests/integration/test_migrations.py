"""Integration tests validating Alembic schema migrations, constraints, RLS, and fresh DB."""

from __future__ import annotations

import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql
from sqlalchemy import Engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_TABLES = {
    "organizations",
    "users",
    "organization_memberships",
    "roles",
    "user_roles",
    "refresh_tokens",
    "organization_invitations",
    "source_systems",
    "ingestion_batches",
    "ingestion_records",
    "customers",
    "customer_identifiers",
    "identity_match_reviews",
    "customer_merge_history",
    "orders",
    "order_items",
    "transactions",
    "audit_logs",
    "ml_models",
    "customer_predictions",
    "customer_segments",
    "customer_segment_members",
    "ml_monitoring_events",
}

EXPECTED_RLS_TABLES = {
    "organizations",
    "organization_memberships",
    "user_roles",
    "organization_invitations",
    "source_systems",
    "ingestion_batches",
    "ingestion_records",
    "customers",
    "customer_identifiers",
    "identity_match_reviews",
    "customer_merge_history",
    "orders",
    "order_items",
    "transactions",
    "audit_logs",
    "ml_models",
    "customer_predictions",
    "customer_segments",
    "customer_segment_members",
    "ml_monitoring_events",
}


def _make_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _replace_db_name(url: str, new_db: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, f"/{new_db}", parsed.query, parsed.fragment))


@pytest.mark.integration
def test_alembic_config_and_history_readable(test_migration_db_url: str) -> None:
    cfg = _make_alembic_config(test_migration_db_url)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["0008_phase8_segments_lifecycle"]


@pytest.mark.integration
def test_phase2_schema_constraints_roles_and_rls_present(admin_engine: Engine) -> None:
    with admin_engine.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert EXPECTED_TABLES.issubset(tables)

        role_names = {r[0] for r in conn.execute(text("SELECT name FROM roles")).fetchall()}
        assert role_names == {"OWNER", "ADMIN", "ANALYST", "SUPPORT_AGENT", "VIEWER"}

        rls_rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity = true"
            )
        ).fetchall()
        rls_map = {r[0]: (r[1], r[2]) for r in rls_rows}
        assert set(rls_map.keys()) == EXPECTED_RLS_TABLES
        for tbl, (enabled, forced) in rls_map.items():
            assert enabled is True and forced is True, f"RLS not forced on {tbl}"

        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "0008_phase8_segments_lifecycle"

        # Confirm key composite tenant FK & partial unique indexes exist.
        indexes = {
            r[0]
            for r in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert "uq_customer_segments_org_model_key_ml" in indexes
        assert "uq_customer_segments_org_key_current_nonml" in indexes
        assert "uq_customer_segments_org_key_ver_nonml" in indexes
        assert "uq_segment_member_org_model_cust_ml" in indexes
        assert "uq_segment_member_org_seg_cust_current_nonml" in indexes
        assert "idx_tx_org_occurred_at" in indexes
        assert "idx_tx_org_order_id" in indexes
        assert "uq_ml_models_active_org_type" in indexes
        assert "uq_org_invitations_active_email" in indexes
        assert "uq_cust_ident_external_id" in indexes
        assert "idx_cust_ident_verified_lookup" in indexes
        assert "uq_match_reviews_pending_record" in indexes
        assert "idx_match_reviews_org_priority_status" in indexes
        assert "idx_merge_history_org_surviving" in indexes
        assert "uq_batches_org_idempotency_key" in indexes
        assert "idx_customers_org_email" in indexes
        assert "idx_customers_org_created" in indexes
        assert "idx_audit_logs_org_time" in indexes


@pytest.mark.integration
def test_fresh_disposable_db_upgrade_downgrade_reupgrade(test_migration_db_url: str) -> None:
    """Validate clean upgrade -> downgrade -> re-upgrade on a throwaway database."""
    temp_db = f"c360_mig_test_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "head")
        # Idempotent repeated upgrade.
        command.upgrade(cfg, "head")

        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert EXPECTED_TABLES.issubset(tables)

        command.downgrade(cfg, "base")
        with psycopg.connect(temp_pg_url) as conn:
            remaining = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert EXPECTED_TABLES.isdisjoint(remaining)

        command.upgrade(cfg, "head")
        with psycopg.connect(temp_pg_url) as conn:
            tables_after = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert EXPECTED_TABLES.issubset(tables_after)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
