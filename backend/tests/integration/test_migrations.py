"""Integration tests validating Alembic migration configuration and upgrade/downgrade cycle."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _make_alembic_config(db_url: str, script_location: Path | None = None) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    if script_location is not None:
        cfg.set_main_option("script_location", str(script_location))
    return cfg


@pytest.mark.integration
def test_alembic_config_and_history_readable(test_db_url: str) -> None:
    cfg = _make_alembic_config(test_db_url)
    script = ScriptDirectory.from_config(cfg)
    assert isinstance(script.get_heads(), list)


@pytest.mark.integration
def test_alembic_temporary_migration_upgrade_and_downgrade(
    test_db_url: str,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    """Prove upgrade/downgrade works on the disposable test DB without leaving demo tables."""
    # Copy alembic environment into a temporary directory with one controlled revision.
    temp_alembic = tmp_path / "alembic_tmp"
    temp_versions = temp_alembic / "versions"
    temp_versions.mkdir(parents=True)

    (temp_alembic / "env.py").write_text(
        (BACKEND_ROOT / "alembic" / "env.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (temp_alembic / "script.py.mako").write_text(
        (BACKEND_ROOT / "alembic" / "script.py.mako").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (temp_versions / "0001_phase1_smoke.py").write_text(
        '"""Temporary Phase 1 migration smoke check."""\n'
        "from __future__ import annotations\n"
        "import sqlalchemy as sa\n"
        "from alembic import op\n"
        'revision = "0001_phase1_smoke"\n'
        "down_revision = None\n"
        "branch_labels = None\n"
        "depends_on = None\n"
        "def upgrade() -> None:\n"
        '    op.create_table("_phase1_smoke", sa.Column("id", sa.Integer(), primary_key=True))\n'
        "def downgrade() -> None:\n"
        '    op.drop_table("_phase1_smoke")\n',
        encoding="utf-8",
    )

    cfg = _make_alembic_config(test_db_url, script_location=temp_alembic)
    try:
        command.upgrade(cfg, "head")
        # Repeated upgrade must remain idempotent and consistent.
        command.upgrade(cfg, "head")
        with db_engine.connect() as conn:
            assert (
                conn.execute(text("SELECT to_regclass('public._phase1_smoke')")).scalar_one()
                is not None
            )
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert rev == "0001_phase1_smoke"

        command.downgrade(cfg, "base")
        with db_engine.connect() as conn:
            assert (
                conn.execute(text("SELECT to_regclass('public._phase1_smoke')")).scalar_one()
                is None
            )
    finally:
        # Guarantee disposable test DB has no leftover smoke table or alembic_version entry.
        with db_engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS public._phase1_smoke"))
            conn.execute(text("DROP TABLE IF EXISTS public.alembic_version"))
