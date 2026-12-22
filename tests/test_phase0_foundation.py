"""Pytest suite executing Phase 0 foundation validation checks."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

# pyrefly: ignore[missing-import]
import validate_docs as vd  # noqa: E402


def test_required_documents_exist_and_non_empty() -> None:
    res = vd.check_required_documents(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_prd_contains_all_mandatory_sections() -> None:
    res = vd.check_prd_sections(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_internal_markdown_links_resolve() -> None:
    res = vd.check_markdown_links(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_requirement_and_story_ids_are_unique() -> None:
    res = vd.check_requirement_ids(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_requirement_traceability_matrix_complete() -> None:
    res = vd.check_traceability(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_mermaid_blocks_structurally_valid() -> None:
    res = vd.check_mermaid_diagrams(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_erd_matches_database_design() -> None:
    res = vd.check_erd_consistency(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_security_env_and_compose_baseline() -> None:
    res = vd.check_security_and_env(ROOT)
    assert res["status"] == "PASS", res["errors"]


def test_no_hardcoded_secrets_detected() -> None:
    res = vd.check_secret_scan(ROOT)
    assert res["status"] == "PASS", res["errors"]


@pytest.mark.skipif(shutil.which("mmdc") is None, reason="Mermaid CLI (mmdc) not installed on PATH")
def test_mermaid_cli_renderer_available() -> None:
    assert shutil.which("mmdc") is not None
