"""Structured validation & data-quality summary accumulator for ingestion batches."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from c360_data_engine.validation.validation_engine import ValidationErrorItem


@dataclass(slots=True)
class QualitySummaryBuilder:
    """Tracks transparent counts and error breakdowns without inventing arbitrary weights."""

    total_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    skipped_rows: int = 0
    processed_rows: int = 0
    validation_duration_ms: float = 0.0
    processing_duration_ms: float = 0.0
    unexpected_columns: tuple[str, ...] = ()
    file_errors: list[dict[str, str | None]] = field(default_factory=list)
    errors_by_code: Counter[str] = field(default_factory=Counter)
    errors_by_field: Counter[str] = field(default_factory=Counter)
    transformation_errors: int = 0
    persistence_errors: int = 0

    def record_row_errors(self, items: list[ValidationErrorItem]) -> None:
        for item in items:
            self.errors_by_code[item.code] += 1
            if item.field:
                self.errors_by_field[item.field] += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_rows": self.total_rows,
            "valid_rows": self.valid_rows,
            "invalid_rows": self.invalid_rows,
            "duplicate_rows": self.duplicate_rows,
            "skipped_rows": self.skipped_rows,
            "processed_rows": self.processed_rows,
            "validation_duration_ms": round(self.validation_duration_ms, 2),
            "processing_duration_ms": round(self.processing_duration_ms, 2),
            "unexpected_columns": list(self.unexpected_columns),
            "error_categories": {
                "file_errors": len(self.file_errors),
                "row_validation_errors": sum(self.errors_by_code.values()),
                "transformation_errors": self.transformation_errors,
                "persistence_errors": self.persistence_errors,
            },
            "file_errors": self.file_errors,
            "errors_by_code": dict(self.errors_by_code.most_common()),
            "errors_by_field": dict(self.errors_by_field.most_common()),
            "methodology": (
                "Unweighted factual counts per validation dimension. "
                "No arbitrary composite score is computed."
            ),
        }
