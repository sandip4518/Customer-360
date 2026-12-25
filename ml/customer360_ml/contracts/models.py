"""Typed contracts for model artifacts and model registry metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from customer360_ml.contracts.evaluation import EvaluationResultContract
from customer360_ml.contracts.status import (
    DatasetProvenance,
    LifecycleTransitionError,
    ModelStatus,
    ModelType,
    validate_activation_eligibility,
)
from customer360_ml.contracts.training import TrainingConfigContract

_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_SAFE_KEY_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9/_.-]*$")


@dataclass(frozen=True, slots=True)
class ArtifactReference:
    """Safe reference to an application-generated serialized model artifact."""

    storage_key: str
    checksum_sha256: str
    size_bytes: int
    serializer: str
    created_at: datetime

    def __post_init__(self) -> None:
        if not _SAFE_KEY_RE.match(self.storage_key) or ".." in self.storage_key:
            raise ValueError(
                "storage_key must be a safe relative key without path traversal ('..')."
            )
        if self.storage_key.startswith("/") or ":" in self.storage_key:
            raise ValueError("storage_key must not be an absolute or drive-prefixed path.")
        if not _SHA256_RE.match(self.checksum_sha256):
            raise ValueError("checksum_sha256 must be a 64-character lowercase hex SHA-256 digest.")
        if self.size_bytes < 0:
            raise ValueError("size_bytes must be non-negative.")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware (UTC).")


@dataclass(frozen=True, slots=True)
class ModelMetadataContract:
    """Canonical metadata describing one organization-scoped model version."""

    model_id: str
    organization_id: str
    model_type: ModelType
    model_version: str
    algorithm: str
    feature_schema_version: str
    dataset_reference: str
    dataset_provenance: DatasetProvenance
    training_config: TrainingConfigContract
    status: ModelStatus
    is_active: bool
    evaluation: EvaluationResultContract | None = None
    artifact: ArtifactReference | None = None
    trained_at: datetime | None = None
    error_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.model_id.strip() or not self.organization_id.strip():
            raise ValueError("model_id and organization_id must not be blank.")
        if self.is_active:
            validate_activation_eligibility(
                status=self.status,
                provenance=self.dataset_provenance,
            )
        if self.status == ModelStatus.RETIRED and self.is_active:
            raise LifecycleTransitionError("Retired models cannot be active.")
        if self.training_config.feature_schema_version != self.feature_schema_version:
            raise ValueError(
                "feature_schema_version mismatch between ModelMetadataContract and training_config."
            )
        if self.evaluation is not None and (
            self.evaluation.feature_schema_version != self.feature_schema_version
        ):
            raise ValueError(
                "feature_schema_version mismatch between ModelMetadataContract and evaluation."
            )
        if self.trained_at is not None and self.trained_at.tzinfo is None:
            raise ValueError("trained_at must be timezone-aware (UTC).")
