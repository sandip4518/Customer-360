"""Enable PostgreSQL Row-Level Security (RLS) and least-privilege runtime grants.

Revision ID: 0002_phase2_rls_and_security
Revises: 0001_phase2_core_schema
Create Date: 2026-12-22
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_phase2_rls_and_security"
down_revision: str | None = "0001_phase2_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Strictly org-scoped business & invitation tables (both USING and WITH CHECK require org match).
STRICT_TENANT_TABLES = (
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
)

# Tables readable with user context for discovery, writable strictly within active org context.
USER_DISCOVERABLE_TENANT_TABLES = (
    "organization_memberships",
    "user_roles",
)

# Standard CRUD tables accessible to the restricted runtime role.
RUNTIME_CRUD_TABLES = (
    "organizations",
    "users",
    "organization_memberships",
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
)

_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
_USER_EXPR = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. Strict tenant isolation policies.
    for table in STRICT_TENANT_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_tenant_isolation ON {table} "
                f"USING (organization_id = {_ORG_EXPR}) "
                f"WITH CHECK (organization_id = {_ORG_EXPR})"
            )
        )

    # 2. User-discoverable tenant tables (membership/roles lookup before active org switch).
    for table in USER_DISCOVERABLE_TENANT_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_select ON {table} FOR SELECT "
                f"USING (organization_id = {_ORG_EXPR} OR user_id = {_USER_EXPR})"
            )
        )
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_insert ON {table} FOR INSERT "
                f"WITH CHECK (organization_id = {_ORG_EXPR})"
            )
        )
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_update ON {table} FOR UPDATE "
                f"USING (organization_id = {_ORG_EXPR}) "
                f"WITH CHECK (organization_id = {_ORG_EXPR})"
            )
        )
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_delete ON {table} FOR DELETE "
                f"USING (organization_id = {_ORG_EXPR})"
            )
        )

    # 3. organizations root table (one-way membership lookup prevents RLS recursion).
    op.execute(sa.text("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE organizations FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            f"CREATE POLICY organizations_select ON organizations FOR SELECT "
            f"USING (id = {_ORG_EXPR} OR EXISTS ("
            f"  SELECT 1 FROM organization_memberships m "
            f"  WHERE m.organization_id = organizations.id "
            f"    AND m.user_id = {_USER_EXPR} "
            f"    AND m.status = 'active'"
            f"))"
        )
    )
    op.execute(
        sa.text(
            f"CREATE POLICY organizations_insert ON organizations FOR INSERT "
            f"WITH CHECK (id = {_ORG_EXPR})"
        )
    )
    op.execute(
        sa.text(
            f"CREATE POLICY organizations_update ON organizations FOR UPDATE "
            f"USING (id = {_ORG_EXPR}) "
            f"WITH CHECK (id = {_ORG_EXPR})"
        )
    )

    # 4. audit_logs (append-only; reads strictly scoped to active org).
    op.execute(sa.text("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            f"CREATE POLICY audit_logs_select ON audit_logs FOR SELECT "
            f"USING (organization_id = {_ORG_EXPR})"
        )
    )
    op.execute(
        sa.text(
            f"CREATE POLICY audit_logs_insert ON audit_logs FOR INSERT "
            f"WITH CHECK (organization_id = {_ORG_EXPR} OR organization_id IS NULL)"
        )
    )

    # 5. Narrow SECURITY DEFINER function for resolving an invitation by exact 256-bit hash.
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION resolve_invitation_by_token_hash(p_token_hash CHAR(64))
            RETURNS TABLE (
                id UUID,
                organization_id UUID,
                email VARCHAR(255),
                role_id UUID,
                status VARCHAR(20),
                expires_at TIMESTAMPTZ
            )
            LANGUAGE sql
            SECURITY DEFINER
            SET search_path = pg_catalog, public
            AS $$
                SELECT i.id, i.organization_id, i.email, i.role_id, i.status, i.expires_at
                FROM public.organization_invitations i
                WHERE i.token_hash = p_token_hash
                LIMIT 1;
            $$;
            """
        )
    )
    op.execute(
        sa.text("REVOKE ALL ON FUNCTION resolve_invitation_by_token_hash(CHAR(64)) FROM PUBLIC")
    )

    # 6. Apply least-privilege grants to the restricted runtime role when present.
    app_role = _runtime_role_name()
    conn = op.get_bind()
    role_exists = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role_name"),
        {"role_name": app_role},
    ).fetchone()
    if role_exists:
        quoted = f'"{app_role}"'
        for table in RUNTIME_CRUD_TABLES:
            op.execute(
                sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {quoted}")
            )
        # Global role catalog is read-only for the runtime role.
        op.execute(sa.text(f"REVOKE ALL ON TABLE roles FROM {quoted}"))
        op.execute(sa.text(f"GRANT SELECT ON TABLE roles TO {quoted}"))
        # Audit logs are strictly append-only (no UPDATE, DELETE, or TRUNCATE).
        op.execute(sa.text(f"REVOKE ALL ON TABLE audit_logs FROM {quoted}"))
        op.execute(sa.text(f"GRANT SELECT, INSERT ON TABLE audit_logs TO {quoted}"))
        # Narrow invitation-hash lookup helper.
        op.execute(
            sa.text(
                f"GRANT EXECUTE ON FUNCTION resolve_invitation_by_token_hash(CHAR(64)) TO {quoted}"
            )
        )


def downgrade() -> None:
    app_role = _runtime_role_name()
    conn = op.get_bind()
    role_exists = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role_name"),
        {"role_name": app_role},
    ).fetchone()
    if role_exists:
        quoted = f'"{app_role}"'
        op.execute(
            sa.text(
                "REVOKE EXECUTE ON FUNCTION resolve_invitation_by_token_hash(CHAR(64)) "
                f"FROM {quoted}"
            )
        )
        for table in (*RUNTIME_CRUD_TABLES, "roles", "audit_logs"):
            op.execute(sa.text(f"REVOKE ALL ON TABLE {table} FROM {quoted}"))

    op.execute(sa.text("DROP FUNCTION IF EXISTS resolve_invitation_by_token_hash(CHAR(64))"))

    op.execute(sa.text("DROP POLICY IF EXISTS audit_logs_insert ON audit_logs"))
    op.execute(sa.text("DROP POLICY IF EXISTS audit_logs_select ON audit_logs"))
    op.execute(sa.text("ALTER TABLE audit_logs NO FORCE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY"))

    op.execute(sa.text("DROP POLICY IF EXISTS organizations_update ON organizations"))
    op.execute(sa.text("DROP POLICY IF EXISTS organizations_insert ON organizations"))
    op.execute(sa.text("DROP POLICY IF EXISTS organizations_select ON organizations"))
    op.execute(sa.text("ALTER TABLE organizations NO FORCE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY"))

    for table in USER_DISCOVERABLE_TENANT_TABLES:
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_delete ON {table}"))
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_update ON {table}"))
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_insert ON {table}"))
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_select ON {table}"))
        op.execute(sa.text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))

    for table in STRICT_TENANT_TABLES:
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"))
        op.execute(sa.text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
