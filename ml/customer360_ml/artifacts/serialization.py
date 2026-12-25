"""Safe local joblib artifact serialization with SHA-256 integrity & path traversal guards.

Note: Only trusted application-generated artifacts created by Customer 360 may be loaded.
Never accept or deserialize user-uploaded pickle/joblib files.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib

from customer360_ml.contracts.models import ArtifactReference

_SAFE_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
_CANONICAL_KEY_RE = re.compile(
    r"^[a-zA-Z0-9][a-zA-Z0-9_-]*/[a-zA-Z0-9][a-zA-Z0-9_-]*/[a-zA-Z0-9][a-zA-Z0-9_-]*\.joblib$"
)


def _validate_segment(val: str, name: str) -> str:
    if not _SAFE_SEGMENT_RE.match(val):
        raise ValueError(f"Unsafe artifact path segment for {name}: {val!r}")
    return val


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_safe_path(storage_root: Path, storage_key: str) -> Path:
    root_resolved = storage_root.resolve()
    target = (root_resolved / storage_key).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Path traversal blocked for storage_key: {storage_key!r}")
    return target


def save_model_artifact(
    storage_root: Path,
    *,
    organization_id: str,
    model_type: str,
    model_id: str,
    model: Any,
) -> ArtifactReference:
    """Atomically write an application-generated model artifact and return SHA-256 metadata."""
    org_seg = _validate_segment(organization_id, "organization_id")
    type_seg = _validate_segment(model_type, "model_type")
    id_seg = _validate_segment(model_id, "model_id")

    storage_key = f"{org_seg}/{type_seg}/{id_seg}.joblib"
    dest = _resolve_safe_path(storage_root, storage_key)
    dest.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, suffix=".tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        joblib.dump(model, tmp_path)
        checksum = _sha256_file(tmp_path)
        size_bytes = tmp_path.stat().st_size
        os.replace(tmp_path, dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return ArtifactReference(
        storage_key=storage_key,
        checksum_sha256=checksum,
        size_bytes=size_bytes,
        serializer="joblib",
        created_at=datetime.now(UTC),
    )


def load_model_artifact(
    storage_root: Path,
    *,
    organization_id: str,
    ref: ArtifactReference,
) -> Any:
    """Verify org scope, canonical key, size, and SHA-256 before loading a trusted artifact.

    Trust boundary: `ref` (especially `checksum_sha256` and `size_bytes`) MUST originate from
    trusted server-side metadata (the `ml_models` table written by Customer 360), never from
    untrusted client input or user-uploaded files.
    """
    org_seg = _validate_segment(organization_id, "organization_id")
    if ref.serializer != "joblib":
        raise ValueError(f"Unsupported artifact serializer: {ref.serializer!r}")
    if not _CANONICAL_KEY_RE.match(ref.storage_key):
        raise ValueError(
            "Artifact storage_key must match '<org_id>/<model_type>/<model_id>.joblib'."
        )
    if not ref.storage_key.startswith(f"{org_seg}/"):
        raise ValueError("Artifact storage_key does not belong to the requested organization.")
    target = _resolve_safe_path(storage_root, ref.storage_key)
    if target.is_symlink():
        raise ValueError("Refusing to load symlinked artifact file.")
    if not target.is_file():
        raise FileNotFoundError(f"Artifact file not found for key '{ref.storage_key}'.")
    actual_sha = _sha256_file(target)
    if actual_sha != ref.checksum_sha256:
        raise ValueError("Artifact SHA-256 integrity check failed; refusing to deserialize.")
    if target.stat().st_size != ref.size_bytes:
        raise ValueError("Artifact size integrity check failed; refusing to deserialize.")
    return joblib.load(target)
