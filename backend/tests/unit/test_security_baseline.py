"""Unit-level repository hygiene checks for Phase 1 security foundations."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


@pytest.mark.unit
def test_no_hardcoded_db_passwords_in_backend_source() -> None:
    dsn_re = re.compile(r"postgresql(?:\+psycopg)?://[^/\s:@]+:[^/\s@]+@")
    offenders: list[str] = []
    for py_file in (BACKEND_ROOT / "app").rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        if dsn_re.search(text):
            offenders.append(py_file.relative_to(BACKEND_ROOT).as_posix())
    assert offenders == [], f"Hardcoded credential DSN found in: {offenders}"


@pytest.mark.unit
def test_alembic_ini_has_no_hardcoded_url() -> None:
    content = (BACKEND_ROOT / "alembic.ini").read_text(encoding="utf-8")
    match = re.search(r"^sqlalchemy\.url[ \t]*=[ \t]*(.*)$", content, re.M)
    assert match is not None
    assert match.group(1).strip() == "", "alembic.ini must not hardcode sqlalchemy.url"


@pytest.mark.unit
def test_gitignore_protects_env_and_venv() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", ".venv/", "__pycache__/", ".pytest_cache/", ".mypy_cache/"):
        assert pattern in gitignore, f".gitignore missing '{pattern}'"
