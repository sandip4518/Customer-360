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
    "interactions",
    "followups",
    "customer_feedback",
    "support_tickets",
    "support_ticket_events",
    "campaigns",
    "campaign_audience_members",
    "campaign_events",
    "rate_limit_buckets",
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
    "interactions",
    "followups",
    "customer_feedback",
    "support_tickets",
    "support_ticket_events",
    "campaigns",
    "campaign_audience_members",
    "campaign_events",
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
    assert heads == ["0013_phase9_db_privileges"]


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
        assert rev == "0013_phase9_db_privileges"

        # Confirm key composite tenant FK & partial unique indexes exist.
        indexes = {
            r[0]
            for r in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert "idx_rate_limit_buckets_expires_at" in indexes
        assert "uq_customer_segments_org_model_key_ml" in indexes
        assert "idx_interactions_org_cust_time" in indexes
        assert "uq_interactions_source_ext" in indexes
        assert "idx_followups_org_status_due" in indexes
        assert "idx_followups_org_cust_due" in indexes
        assert "uq_feedback_interaction" in indexes
        assert "uq_feedback_source_ext" in indexes
        assert "uq_support_tickets_source_ext" in indexes
        assert "idx_support_tickets_org_cust_opened" in indexes
        assert "idx_support_tickets_org_status_prio_opened" in indexes
        assert "idx_ticket_events_org_ticket_time" in indexes
        assert "idx_interactions_org_ticket_time" in indexes
        assert "uq_campaigns_source_ext" in indexes
        assert "idx_campaigns_org_status_created" in indexes
        assert "idx_camp_aud_org_camp_curr" in indexes
        assert "uq_camp_events_source_ext" in indexes
        assert "uq_camp_events_org_camp_ext" in indexes
        assert "idx_camp_events_org_camp_type_time" in indexes
        assert "idx_camp_events_org_cust_time" in indexes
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


@pytest.mark.integration
def test_migration_0008_preserves_and_backfills_preexisting_ml_segments(
    test_migration_db_url: str,
) -> None:
    """Seed representative ML segment & member rows at 0007, upgrade to 0008, verify & revert."""
    temp_db = f"c360_mig0008_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)

    org_id = uuid.uuid4()
    c1 = uuid.uuid4()
    c2 = uuid.uuid4()
    model_id = uuid.uuid4()
    seg_id = uuid.uuid4()
    m1 = uuid.uuid4()
    m2 = uuid.uuid4()

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0007_phase7_ml_monitoring")

        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO organizations (id, name, slug, default_currency, timezone) "
                    "VALUES (%s, 'Pre0008 Org', %s, 'USD', 'UTC')",
                    (org_id, f"pre0008-{uuid.uuid4().hex[:8]}"),
                )
                cur.execute(
                    "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                    "VALUES (%s, %s, 'Cust One', 'active'), (%s, %s, 'Cust Two', 'active')",
                    (c1, org_id, c2, org_id),
                )
                cur.execute(
                    "INSERT INTO ml_models "
                    "(id, organization_id, model_type, model_name, version, algorithm, status, "
                    "is_active, dataset_provenance, dataset_reference, feature_schema_version, "
                    "feature_definitions_version, currency_code) "
                    "VALUES (%s, %s, 'kmeans_segmentation', 'Legacy KM', 'v1.0.0', 'KMeans', "
                    "'trained', false, 'synthetic_test', 'legacy_ds', 'v1.0.0', 'v1.0.0', 'USD')",
                    (model_id, org_id),
                )
                cur.execute(
                    "INSERT INTO customer_segments "
                    "(id, organization_id, model_id, segment_key, display_name, currency_code) "
                    "VALUES (%s, %s, %s, 'cluster_0', 'cluster_0', 'USD')",
                    (seg_id, org_id, model_id),
                )
                cur.execute(
                    "INSERT INTO customer_segment_members "
                    "(id, organization_id, segment_id, model_id, customer_id) "
                    "VALUES (%s, %s, %s, %s, %s), (%s, %s, %s, %s, %s)",
                    (m1, org_id, seg_id, model_id, c1, m2, org_id, seg_id, model_id, c2),
                )
            conn.commit()

        # Upgrade 0007 -> 0008 with pre-existing ML rows present.
        command.upgrade(cfg, "0008_phase8_segments_lifecycle")
        with psycopg.connect(temp_pg_url) as conn:
            seg_row = conn.execute(
                "SELECT organization_id, model_id, segment_type, segment_key, snapshot_version, "
                "is_current, is_active, lifecycle_status, member_count, last_refreshed_at "
                "FROM customer_segments WHERE id = %s",
                (seg_id,),
            ).fetchone()
            assert seg_row == (
                org_id,
                model_id,
                "ml_kmeans",
                "cluster_0",
                1,
                True,
                True,
                "active",
                2,  # Backfilled accurately from customer_segment_members!
                None,
            )

            mem_rows = conn.execute(
                "SELECT customer_id, model_id, source_type, snapshot_version, is_current, "
                "removed_at FROM customer_segment_members WHERE segment_id = %s "
                "ORDER BY customer_id",
                (seg_id,),
            ).fetchall()
            assert len(mem_rows) == 2
            for cid, mid, stype, ver, curr, rem in mem_rows:
                assert cid in {c1, c2}
                assert mid == model_id
                assert stype == "ml_kmeans"
                assert ver == 1
                assert curr is True
                assert rem is None

            rls = conn.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('customer_segments', 'customer_segment_members')"
            ).fetchall()
            assert len(rls) == 2
            for _, enabled, forced in rls:
                assert enabled is True and forced is True

        # Downgrade 0008 -> 0007 preserves all ML rows intact (since zero non-ML rows exist).
        command.downgrade(cfg, "0007_phase7_ml_monitoring")
        with psycopg.connect(temp_pg_url) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM customer_segments WHERE id = %s AND model_id = %s",
                (seg_id, model_id),
            ).fetchone() == (1,)
            assert conn.execute(
                "SELECT COUNT(*) FROM customer_segment_members WHERE segment_id = %s",
                (seg_id,),
            ).fetchone() == (2,)

        # Re-upgrade 0007 -> 0008 remains idempotent and re-backfills member_count = 2.
        command.upgrade(cfg, "0008_phase8_segments_lifecycle")
        with psycopg.connect(temp_pg_url) as conn:
            cnt = conn.execute(
                "SELECT member_count, segment_type FROM customer_segments WHERE id = %s",
                (seg_id,),
            ).fetchone()
            assert cnt == (2, "ml_kmeans")
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))


@pytest.mark.integration
def test_migration_0009_roundtrip_and_role_permissions_sync(
    test_migration_db_url: str,
) -> None:
    """Explicit 0008 -> 0009 -> 0008 -> 0009 round-trip verifying tables, RLS & role perms."""
    temp_db = f"c360_mig0009_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0008_phase8_segments_lifecycle")
        command.upgrade(cfg, "0009_phase8_interactions")

        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert {"interactions", "followups", "customer_feedback"}.issubset(tables)
            rls = conn.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('interactions', 'followups', 'customer_feedback')"
            ).fetchall()
            assert len(rls) == 3
            for _, enabled, forced in rls:
                assert enabled is True and forced is True
            owner_perms = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'OWNER'"
            ).fetchone()
            assert owner_perms is not None and "interactions:read_internal" in owner_perms[0]
            support_perms = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'SUPPORT_AGENT'"
            ).fetchone()
            assert (
                support_perms is not None and "interactions:read_internal" not in support_perms[0]
            )

        command.downgrade(cfg, "0008_phase8_segments_lifecycle")
        with psycopg.connect(temp_pg_url) as conn:
            tables_after_down = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert {"interactions", "followups", "customer_feedback"}.isdisjoint(tables_after_down)
            assert {"customer_segments", "customer_segment_members"}.issubset(tables_after_down)
            owner_perms_down = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'OWNER'"
            ).fetchone()
            assert (
                owner_perms_down is not None
                and "interactions:read_internal" not in owner_perms_down[0]
            )

        command.upgrade(cfg, "0009_phase8_interactions")
        with psycopg.connect(temp_pg_url) as conn:
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            assert rev == ("0009_phase8_interactions",)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))


@pytest.mark.integration
def test_migration_0010_roundtrip_preserves_stage3_interactions(
    test_migration_db_url: str,
) -> None:
    """Explicit 0009 -> 0010 -> 0009 -> 0010 round-trip preserving Stage 3 interactions."""
    temp_db = f"c360_mig0010_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)
    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    int_id = uuid.uuid4()

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0009_phase8_interactions")
        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO organizations (id, name, slug, default_currency, timezone) "
                    "VALUES (%s, 'Pre0010 Org', %s, 'USD', 'UTC')",
                    (org_id, f"pre0010-{uuid.uuid4().hex[:8]}"),
                )
                cur.execute(
                    "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                    "VALUES (%s, %s, 'Stage3 Cust', 'active')",
                    (cust_id, org_id),
                )
                cur.execute(
                    "INSERT INTO interactions (id, organization_id, customer_id, interaction_type, "
                    "visibility, occurred_at) VALUES (%s, %s, %s, 'call', 'workspace', now())",
                    (int_id, org_id, cust_id),
                )
            conn.commit()

        command.upgrade(cfg, "0010_phase8_support_tickets")
        with psycopg.connect(temp_pg_url) as conn:
            row = conn.execute(
                "SELECT support_ticket_id FROM interactions WHERE id = %s", (int_id,)
            ).fetchone()
            assert row == (None,)
            rls = conn.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('support_tickets', 'support_ticket_events')"
            ).fetchall()
            assert len(rls) == 2
            for _, enabled, forced in rls:
                assert enabled is True and forced is True
            sa_perms = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'SUPPORT_AGENT'"
            ).fetchone()
            assert sa_perms is not None and "support_tickets:resolve" in sa_perms[0]
            assert "support_tickets:import" not in sa_perms[0]

        command.downgrade(cfg, "0009_phase8_interactions")
        with psycopg.connect(temp_pg_url) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM interactions WHERE id = %s", (int_id,)
            ).fetchone() == (1,)
            rem = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert {"support_tickets", "support_ticket_events"}.isdisjoint(rem)
            sa_perms_down = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'SUPPORT_AGENT'"
            ).fetchone()
            assert sa_perms_down is not None and "support_tickets:resolve" not in sa_perms_down[0]

        command.upgrade(cfg, "0010_phase8_support_tickets")
        with psycopg.connect(temp_pg_url) as conn:
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            assert rev == ("0010_phase8_support_tickets",)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))


@pytest.mark.integration
def test_migration_0011_roundtrip_preserves_stage4_tickets(
    test_migration_db_url: str,
) -> None:
    """Explicit 0010 -> 0011 -> 0010 -> 0011 round-trip preserving Stage 4 support_tickets."""
    temp_db = f"c360_mig0011_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)
    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    tkt_id = uuid.uuid4()

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0010_phase8_support_tickets")
        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO organizations (id, name, slug, default_currency, timezone) "
                    "VALUES (%s, 'Pre0011 Org', %s, 'USD', 'UTC')",
                    (org_id, f"pre0011-{uuid.uuid4().hex[:8]}"),
                )
                cur.execute(
                    "INSERT INTO customers (id, organization_id, full_name, lifecycle_status) "
                    "VALUES (%s, %s, 'Stage4 Cust', 'active')",
                    (cust_id, org_id),
                )
                cur.execute(
                    "INSERT INTO support_tickets (id, organization_id, customer_id, "
                    "ticket_number, subject, category, priority, status, opened_at) "
                    "VALUES (%s, %s, %s, 'SUP-000001', 'Billing help', 'billing', "
                    "'medium', 'open', now())",
                    (tkt_id, org_id, cust_id),
                )
            conn.commit()

        command.upgrade(cfg, "0011_phase8_campaigns")
        with psycopg.connect(temp_pg_url) as conn:
            rls = conn.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('campaigns', 'campaign_audience_members', 'campaign_events')"
            ).fetchall()
            assert len(rls) == 3
            for _, enabled, forced in rls:
                assert enabled is True and forced is True
            viewer_perms = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'VIEWER'"
            ).fetchone()
            assert viewer_perms is not None and "campaigns:read" in viewer_perms[0]
            assert "campaigns:read_events" not in viewer_perms[0]
            analyst_perms = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'ANALYST'"
            ).fetchone()
            assert analyst_perms is not None and "campaigns:read_events" in analyst_perms[0]
            assert "campaigns:import" not in analyst_perms[0]

        command.downgrade(cfg, "0010_phase8_support_tickets")
        with psycopg.connect(temp_pg_url) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM support_tickets WHERE id = %s", (tkt_id,)
            ).fetchone() == (1,)
            rem = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert {
                "campaigns",
                "campaign_audience_members",
                "campaign_events",
            }.isdisjoint(rem)
            viewer_down = conn.execute(
                "SELECT permissions_json FROM roles WHERE name = 'VIEWER'"
            ).fetchone()
            assert viewer_down is not None and "campaigns:read" not in viewer_down[0]

        command.upgrade(cfg, "0011_phase8_campaigns")
        with psycopg.connect(temp_pg_url) as conn:
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            assert rev == ("0011_phase8_campaigns",)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))


@pytest.mark.integration
def test_migration_0012_roundtrip_preserves_stage5_campaigns(
    test_migration_db_url: str,
) -> None:
    """Explicit 0011 -> 0012 -> 0011 -> 0012 round-trip verifying rate_limit_buckets."""
    temp_db = f"c360_mig0012_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)
    org_id = uuid.uuid4()
    camp_id = uuid.uuid4()

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0011_phase8_campaigns")
        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO organizations (id, name, slug, default_currency, timezone) "
                    "VALUES (%s, 'Pre0012 Org', %s, 'USD', 'UTC')",
                    (org_id, f"pre0012-{uuid.uuid4().hex[:8]}"),
                )
                cur.execute(
                    "INSERT INTO campaigns (id, organization_id, campaign_code, name) "
                    "VALUES (%s, %s, 'CMP-0001', 'Keep Me')",
                    (camp_id, org_id),
                )
            conn.commit()

        command.upgrade(cfg, "0012_phase9_rate_limits")
        with psycopg.connect(temp_pg_url) as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert "rate_limit_buckets" in tables
            rls_flag = conn.execute(
                "SELECT relrowsecurity FROM pg_class WHERE relname = 'rate_limit_buckets'"
            ).fetchone()
            assert rls_flag == (False,)

        command.downgrade(cfg, "0011_phase8_campaigns")
        with psycopg.connect(temp_pg_url) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM campaigns WHERE id = %s", (camp_id,)
            ).fetchone() == (1,)
            rem = {
                r[0]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                ).fetchall()
            }
            assert "rate_limit_buckets" not in rem

        command.upgrade(cfg, "0012_phase9_rate_limits")
        with psycopg.connect(temp_pg_url) as conn:
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            assert rev == ("0012_phase9_rate_limits",)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))


@pytest.mark.integration
def test_migration_0013_roundtrip_and_revoked_delete_grants(
    test_migration_db_url: str,
    admin_engine: Engine,
) -> None:
    """Verify 0012 -> 0013 -> 0012 -> 0013 round-trip and customer360_app DELETE restrictions."""
    revoked_tables = {
        "customers",
        "customer_identifiers",
        "customer_merge_history",
        "identity_match_reviews",
        "ingestion_batches",
        "orders",
        "order_items",
        "transactions",
        "organizations",
        "organization_invitations",
        "refresh_tokens",
        "source_systems",
        "users",
    }
    required_delete_tables = {
        "user_roles",
        "organization_memberships",
        "ingestion_records",
        "rate_limit_buckets",
    }
    with admin_engine.connect() as conn:
        delete_grants = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.role_table_grants "
                    "WHERE grantee = 'customer360_app' AND table_schema = 'public' "
                    "AND privilege_type = 'DELETE'"
                )
            ).fetchall()
        }
    assert revoked_tables.isdisjoint(delete_grants)
    assert required_delete_tables.issubset(delete_grants)

    temp_db = f"c360_mig0013_{uuid.uuid4().hex[:8]}"
    admin_pg_url = test_migration_db_url.replace("postgresql+psycopg://", "postgresql://")
    temp_alembic_url = _replace_db_name(test_migration_db_url, temp_db)

    with psycopg.connect(admin_pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        cfg = _make_alembic_config(temp_alembic_url)
        command.upgrade(cfg, "0012_phase9_rate_limits")
        command.upgrade(cfg, "0013_phase9_db_privileges")
        temp_pg_url = temp_alembic_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(temp_pg_url) as conn:
            d1 = {
                r[0]
                for r in conn.execute(
                    "SELECT table_name FROM information_schema.role_table_grants "
                    "WHERE grantee = 'customer360_app' AND table_schema = 'public' "
                    "AND privilege_type = 'DELETE'"
                ).fetchall()
            }
            assert revoked_tables.isdisjoint(d1)
        command.downgrade(cfg, "0012_phase9_rate_limits")
        with psycopg.connect(temp_pg_url) as conn:
            d2 = {
                r[0]
                for r in conn.execute(
                    "SELECT table_name FROM information_schema.role_table_grants "
                    "WHERE grantee = 'customer360_app' AND table_schema = 'public' "
                    "AND privilege_type = 'DELETE'"
                ).fetchall()
            }
            assert revoked_tables.issubset(d2)
        command.upgrade(cfg, "0013_phase9_db_privileges")
        with psycopg.connect(temp_pg_url) as conn:
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            assert rev == ("0013_phase9_db_privileges",)
    finally:
        with psycopg.connect(admin_pg_url, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
