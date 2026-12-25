# Phase 7 — Safe Artifact-Storage Design (Stage 2)

**Status:** Design only — **no storage service implemented yet** (scheduled for Stage 5)

## 1. Security Requirements

1. **Private storage root:** Local artifacts live under a configurable private backend directory (default `var/ml_artifacts/`, outside any public static folder and Git-ignored).
2. **Generated storage keys only:** Format:
   ```text
   <organization_id>/<model_type>/<model_id>.joblib
   ```
   Every path component is validated against UUID/allowlist regexes; original filenames or client-supplied paths are **never** accepted.
3. **Path traversal prevention:** Before any read or write, resolve the target path with `Path.resolve()` and assert `target.is_relative_to(storage_root.resolve())`. Reject absolute paths, drive prefixes, and `..` segments (already enforced by `ArtifactReference`).
4. **Checksum integrity:** Write computes lowercase hex SHA-256 and byte size; both are persisted in `ml_models` (`artifact_checksum_sha256`, `artifact_size_bytes`). Every load verifies the file exists, matches the recorded SHA-256 digest, and matches `organization_id` before deserializing.
5. **Trusted application-generated artifacts only (Explicit `joblib.load` Trust Boundary):**
   - `joblib.load` invokes Python pickle deserialization. Therefore, SHA-256 verification **only** guarantees safety when `ArtifactReference` (`storage_key`, `checksum_sha256`, `size_bytes`, `serializer`) is read from **trusted server-side metadata** (`ml_models` table populated exclusively by Customer 360's training service) — **never** from client request bodies or user uploads.
   - `load_model_artifact` additionally enforces: `serializer == "joblib"`, exact canonical 3-segment key `<org_id>/<model_type>/<model_id>.joblib`, organization prefix match, no symlink targets (`not target.is_symlink()`), exact byte-size match, and SHA-256 match prior to `joblib.load`.
   - `var/ml_artifacts/` must be writable exclusively by the backend service account (never mounted into user-writable or public static directories).
   - **Never** accept, upload, or deserialize user-provided `.pkl` / `.joblib` files.
6. **Atomic writes:** Write to a temporary file inside the same directory, compute SHA-256, and atomically rename (`os.replace`) into place. Clean up temp files on failure.
7. **No DB BLOBs:** Serialized model artifacts are never stored directly in PostgreSQL.

## 2. Backend Storage Interface (Stage 5)

```python
class ArtifactStorage(Protocol):
    def save(self, *, organization_id: UUID, model_type: str, model_id: UUID, model: Any) -> ArtifactReference: ...
    def load(self, *, organization_id: UUID, ref: ArtifactReference) -> Any: ...
    def delete(self, *, organization_id: UUID, ref: ArtifactReference) -> None: ...
```

## 3. Local-Storage Limitations (Documented Honestly)

- **Single-instance only:** Local filesystem storage is not shared across horizontally scaled containers or ephemeral Render dynos.
- **No built-in versioning/replication:** Deleting or redeploying a container wipes local `var/ml_artifacts/`.
- **Future migration path:** The `ArtifactStorage` protocol cleanly swaps to S3/GCS/R2 object storage in Phase 10 without touching ML code or API contracts.
