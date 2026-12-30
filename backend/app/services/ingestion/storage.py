"""Private local file-storage abstraction compatible with future object storage migration.

Limitations (Phase 3):
- Files live on local disk outside any static/public route.
- Not shared across multiple horizontally scaled backend instances.
- Production SaaS deployments should swap this behind the FileStorage protocol for S3/GCS.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Protocol


class StorageError(Exception):
    """Raised when private upload storage fails safely."""


class FileStorage(Protocol):
    """Protocol enabling future migration from local disk to cloud object storage."""

    def save_stream(self, *, organization_id: uuid.UUID, extension: str, data: bytes) -> str:
        """Persist bytes under an opaque server-generated key and return that key."""
        ...

    def resolve_path(self, storage_key: str) -> Path:
        """Resolve an opaque storage key safely inside the private root."""
        ...

    def delete(self, storage_key: str) -> None:
        """Remove a stored file best-effort without raising if already absent."""
        ...


class LocalPrivateStorage:
    """Stores uploaded files under `<root>/<org_uuid>/<file_uuid>.<ext>` outside web roots."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def save_stream(self, *, organization_id: uuid.UUID, extension: str, data: bytes) -> str:
        safe_ext = extension.lower().lstrip(".")
        if safe_ext not in {"csv", "xlsx"}:
            raise StorageError("Disallowed storage extension.")
        org_dir = (self._base_dir / str(organization_id)).resolve()
        if not org_dir.is_relative_to(self._base_dir):
            raise StorageError("Invalid storage directory boundary.")
        org_dir.mkdir(parents=True, exist_ok=True)

        storage_key = f"{organization_id}/{uuid.uuid4()}.{safe_ext}"
        target = self.resolve_path(storage_key)
        temp_target = target.with_suffix(f".{safe_ext}.tmp")
        try:
            temp_target.write_bytes(data)
            temp_target.replace(target)
        except OSError as exc:
            if temp_target.exists():
                temp_target.unlink(missing_ok=True)
            raise StorageError("Failed to persist uploaded file.") from exc
        return storage_key

    def resolve_path(self, storage_key: str) -> Path:
        if ".." in storage_key or "\\" in storage_key or storage_key.startswith("/"):
            raise StorageError("Invalid storage key.")
        raw_candidate = self._base_dir / storage_key
        # Reject symlinks before resolving so intra-root links cannot cross tenant directories.
        if raw_candidate.is_symlink() or raw_candidate.parent.is_symlink():
            raise StorageError("Symlinks are forbidden inside upload storage.")
        candidate = raw_candidate.resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise StorageError("Storage key escaped private root directory.")
        if candidate.exists() and not candidate.is_file():
            raise StorageError("Storage path must refer to a regular file.")
        return candidate

    def delete(self, storage_key: str) -> None:
        try:
            target = self.resolve_path(storage_key)
            target.unlink(missing_ok=True)
        except (StorageError, OSError):
            return
