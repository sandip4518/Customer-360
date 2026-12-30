"""Unit tests for Phase 9 Stage 4 logging, audit, upload, and ML artifact hardening."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from c360_data_engine.ingestion.file_inspector import FileInspectionError, inspect_file

from app.core.exceptions import ValidationAppError
from app.core.logging import JsonFormatter, SensitiveDataFilter
from app.services.audit import sanitize_audit_metadata
from app.services.ingestion.storage import LocalPrivateStorage, StorageError
from app.services.ml_registry_service import verify_registry_artifact_integrity


@pytest.mark.unit
def test_recursive_sanitization_handles_nested_lists_tuples_and_depth_cap() -> None:
    payload = {
        "events": [
            {
                "password": "my-secret-password",
                "nested": (
                    {"api_key": "k-123", "dsn": "postgresql://u:pw@db/prod"},
                    "Bearer eyJ.abc.def",
                ),
            },
            "postgresql+psycopg://svc:supersecret@localhost:5433/db",
        ],
        "safe_count": 3,
    }
    cleaned = sanitize_audit_metadata(payload)
    dumped = json.dumps(cleaned)
    for forbidden in ("my-secret-password", "k-123", "supersecret", "eyJ.abc.def", "u:pw@"):
        assert forbidden not in dumped
    assert cleaned["safe_count"] == 3
    assert cleaned["events"][0]["password"] == "[REDACTED]"
    assert cleaned["events"][0]["nested"][0]["api_key"] == "[REDACTED]"
    assert "Bearer [REDACTED]" in cleaned["events"][0]["nested"][1]

    # Deeply nested input truncates safely without RecursionError.
    deep: Any = "leaf"
    for _ in range(25):
        deep = [deep]
    bounded = sanitize_audit_metadata({"deep": deep})
    assert "TRUNCATED_DEPTH" in json.dumps(bounded)

    # Structured logging applies same recursive list/tuple redaction.
    record = logging.LogRecord(
        name="test.sec4",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Nested %s",
        args=([{"token": "tok-secret"}, "Bearer xyz.123"],),
        exc_info=None,
    )
    SensitiveDataFilter().filter(record)
    record.extra_list = [{"refresh_token": "rt-999", "note": "Bearer qrs.456"}]
    out = JsonFormatter().format(record)
    for forbidden in ("tok-secret", "xyz.123", "rt-999", "qrs.456"):
        assert forbidden not in out


@pytest.mark.unit
def test_csv_nul_byte_past_64kib_is_rejected(tmp_path: Path) -> None:
    csv_path = tmp_path / "late_nul.csv"
    header = b"email,full_name\n"
    padding = b"a@example.com,Alice\n" * 4000  # > 70 KiB
    assert len(header + padding) > 65536
    csv_path.write_bytes(header + padding + b"bad\x00row,Bob\n")

    with pytest.raises(FileInspectionError) as exc:
        inspect_file(
            csv_path,
            original_filename="late_nul.csv",
            content_type="text/csv",
            max_file_size_bytes=10 * 1024 * 1024,
        )
    assert exc.value.code == "MALFORMED_CSV"


@pytest.mark.unit
def test_xlsx_zip_entry_count_limit_blocks_entry_bomb(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "many_entries.xlsx"
    with zipfile.ZipFile(xlsx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        for idx in range(60):
            zf.writestr(f"xl/extra/item_{idx}.xml", f"<x>{idx}</x>")

    with pytest.raises(FileInspectionError) as exc:
        inspect_file(
            xlsx_path,
            original_filename="many_entries.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            max_file_size_bytes=10 * 1024 * 1024,
            max_xlsx_entries=50,
        )
    assert exc.value.code == "XLSX_ENTRY_LIMIT"


@pytest.mark.unit
def test_storage_and_ml_artifact_reject_traversal_and_cross_tenant_symlinks(tmp_path: Path) -> None:
    upload_root = tmp_path / "uploads"
    storage = LocalPrivateStorage(upload_root)
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    key_a = storage.save_stream(organization_id=org_a, extension="csv", data=b"a,b\n1,2\n")
    path_a = storage.resolve_path(key_a)
    assert path_a.is_file()

    with pytest.raises(StorageError):
        storage.resolve_path("../escape.csv")

    # Attempt symlink inside org_b pointing to org_a file (skip cleanly if OS denies symlinks).
    org_b_dir = upload_root / str(org_b)
    org_b_dir.mkdir(parents=True, exist_ok=True)
    symlink_path = org_b_dir / "linked.csv"
    symlink_created = False
    try:
        os.symlink(path_a, symlink_path)
        symlink_created = True
    except OSError:
        symlink_created = False

    if symlink_created:
        with pytest.raises(StorageError):
            storage.resolve_path(f"{org_b}/linked.csv")

    # ML artifact verifier enforces org prefix, checksum, byte size, and symlink ban.
    art_root = tmp_path / "artifacts"
    art_org_a = art_root / str(org_a)
    art_org_b = art_root / str(org_b)
    art_org_a.mkdir(parents=True, exist_ok=True)
    art_org_b.mkdir(parents=True, exist_ok=True)
    payload = b"trusted-model-bytes"
    file_a = art_org_a / "model.joblib"
    file_a.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    valid_model = SimpleNamespace(
        artifact_key=f"{org_a}/model.joblib",
        artifact_checksum_sha256=digest,
        artifact_size_bytes=len(payload),
    )
    assert (
        verify_registry_artifact_integrity(
            art_root,
            organization_id=org_a,
            model=valid_model,  # type: ignore[arg-type]
        )
        is True
    )

    # Tampered checksum rejected.
    bad_hash_model = SimpleNamespace(
        artifact_key=f"{org_a}/model.joblib",
        artifact_checksum_sha256="0" * 64,
        artifact_size_bytes=len(payload),
    )
    with pytest.raises(ValidationAppError):
        verify_registry_artifact_integrity(
            art_root,
            organization_id=org_a,
            model=bad_hash_model,  # type: ignore[arg-type]
        )

    # Cross-org prefix rejected.
    with pytest.raises(ValidationAppError):
        verify_registry_artifact_integrity(
            art_root,
            organization_id=org_b,
            model=valid_model,  # type: ignore[arg-type]
        )

    # Intra-root symlink from org_b -> org_a rejected BEFORE resolve().
    if symlink_created:
        art_link = art_org_b / "stolen.joblib"
        os.symlink(file_a, art_link)
        link_model = SimpleNamespace(
            artifact_key=f"{org_b}/stolen.joblib",
            artifact_checksum_sha256=digest,
            artifact_size_bytes=len(payload),
        )
        with pytest.raises(ValidationAppError):
            verify_registry_artifact_integrity(
                art_root,
                organization_id=org_b,
                model=link_model,  # type: ignore[arg-type]
            )
