"""Unit tests for backend private storage, state machine, and ingestion helpers."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.exceptions import ConflictError
from app.services.ingestion.ingestion_status import BatchStatus, assert_valid_transition
from app.services.ingestion.storage import LocalPrivateStorage, StorageError


@pytest.mark.unit
def test_local_private_storage_roundtrip_and_traversal_guard(tmp_path: Path) -> None:
    storage = LocalPrivateStorage(tmp_path / "uploads")
    org_id = uuid.uuid4()
    key = storage.save_stream(organization_id=org_id, extension="csv", data=b"a,b\n1,2\n")
    resolved = storage.resolve_path(key)
    assert resolved.is_file()
    assert resolved.is_relative_to(storage.base_dir)
    assert ".." not in key

    for bad_key in ("../escape.csv", "a\\b.csv", "/etc/passwd"):
        with pytest.raises(StorageError):
            storage.resolve_path(bad_key)

    with pytest.raises(StorageError):
        storage.save_stream(organization_id=org_id, extension="exe", data=b"MZ")

    storage.delete(key)
    assert not resolved.exists()


@pytest.mark.unit
def test_batch_state_machine_enforces_valid_transitions() -> None:
    assert_valid_transition("pending", BatchStatus.VALIDATING)
    assert_valid_transition("validating", BatchStatus.PROCESSING)
    assert_valid_transition("processing", BatchStatus.COMPLETED)
    assert_valid_transition("processing", BatchStatus.COMPLETED_WITH_ERRORS)
    assert_valid_transition("completed_with_errors", BatchStatus.VALIDATING)
    assert_valid_transition("failed", BatchStatus.VALIDATING)
    assert_valid_transition("pending", BatchStatus.CANCELLED)

    for current, target in (
        ("completed", BatchStatus.VALIDATING),
        ("completed", BatchStatus.CANCELLED),
        ("cancelled", BatchStatus.PROCESSING),
        ("pending", BatchStatus.COMPLETED),
    ):
        with pytest.raises(ConflictError) as exc:
            assert_valid_transition(current, target)
        assert exc.value.code == "INVALID_STATE_TRANSITION"
