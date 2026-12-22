"""Bootstrap the restricted non-superuser PostgreSQL runtime role for RLS enforcement.

Run with an admin/migration connection via env vars (NEVER hardcode passwords):
    MIGRATION_DATABASE_URL=postgresql+psycopg://...
    APP_DB_USER=customer360_app
    APP_DB_PASSWORD=<strong-secret>
    APP_DB_NAME=customer360
"""

from __future__ import annotations

import os
import re
import sys

import psycopg
from psycopg import sql

_SAFE_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def bootstrap_runtime_role(
    *,
    admin_url: str,
    app_user: str,
    app_password: str,
    app_db_name: str,
) -> None:
    """Create or update the restricted runtime DB role and grant least-privilege access."""
    if not _SAFE_IDENT_RE.match(app_user):
        raise ValueError(f"Unsafe role identifier: {app_user!r}")
    if not _SAFE_IDENT_RE.match(app_db_name):
        raise ValueError(f"Unsafe database identifier: {app_db_name!r}")
    if len(app_password) < 12:
        raise ValueError("APP_DB_PASSWORD must be at least 12 characters.")

    psycopg_url = admin_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(psycopg_url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,)).fetchone()
        if not exists:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOINHERIT NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(app_user), sql.Literal(app_password))
            )
        else:
            conn.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOINHERIT NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(app_user), sql.Literal(app_password))
            )

        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(app_db_name), sql.Identifier(app_user)
            )
        )
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(app_user)))
        # Ensure app role cannot create tables/objects in public.
        conn.execute(
            sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(sql.Identifier(app_user))
        )


def main() -> int:
    admin_url = os.getenv("MIGRATION_DATABASE_URL", "")
    app_user = os.getenv("APP_DB_USER", "customer360_app")
    app_password = os.getenv("APP_DB_PASSWORD", "")
    app_db_name = os.getenv("APP_DB_NAME", "customer360")
    if not admin_url or not app_password:
        print("Error: MIGRATION_DATABASE_URL and APP_DB_PASSWORD must be set.", file=sys.stderr)
        return 1
    bootstrap_runtime_role(
        admin_url=admin_url,
        app_user=app_user,
        app_password=app_password,
        app_db_name=app_db_name,
    )
    print(f"Bootstrapped restricted role '{app_user}' on database '{app_db_name}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
