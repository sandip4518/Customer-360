"""File-level and row-level validation engine supporting multiple errors per row."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from c360_data_engine.transformation.normalization import (
    clean_string,
    normalize_currency,
    normalize_datetime_utc,
    normalize_decimal,
    normalize_email,
    normalize_header,
    normalize_integer,
    normalize_phone,
)
from c360_data_engine.validation.schema_registry import DatasetSchema, FieldSpec


@dataclass(frozen=True, slots=True)
class ValidationErrorItem:
    """Single structured validation error (safe; avoids storing sensitive raw values)."""

    code: str
    field: str | None
    message: str

    def to_dict(self) -> dict[str, str | None]:
        return {"code": self.code, "field": self.field, "message": self.message}


@dataclass(frozen=True, slots=True)
class HeaderValidationResult:
    """Outcome of header inspection & explicit column mapping."""

    is_valid: bool
    raw_headers: tuple[str, ...]
    mapped_headers: dict[str, str]  # raw_header -> canonical_field_name
    unexpected_columns: tuple[str, ...]
    errors: tuple[ValidationErrorItem, ...]


@dataclass(slots=True)
class RowValidationResult:
    """Outcome of validating and normalizing a single source row."""

    row_number: int
    status: str  # "valid" | "failed"
    normalized_values: dict[str, Any] = field(default_factory=dict)
    errors: list[ValidationErrorItem] = field(default_factory=list)


def validate_headers(
    raw_headers: list[str],
    schema: DatasetSchema,
    *,
    column_mapping: dict[str, str] | None = None,
) -> HeaderValidationResult:
    """Validate required headers, duplicates, empties, and explicit/controlled mappings."""
    errors: list[ValidationErrorItem] = []
    seen_normalized: dict[str, str] = {}
    mapped: dict[str, str] = {}
    unexpected: list[str] = []

    explicit_overrides: dict[str, str] = {}
    if column_mapping:
        for src_col, target_col in column_mapping.items():
            norm_src = normalize_header(src_col)
            norm_target = normalize_header(target_col)
            if norm_target not in schema.fields:
                errors.append(
                    ValidationErrorItem(
                        code="INVALID_COLUMN_MAPPING",
                        field=src_col,
                        message=(
                            f"Target field '{target_col}' is not defined for dataset "
                            f"'{schema.dataset_type}'."
                        ),
                    )
                )
            else:
                explicit_overrides[norm_src] = norm_target

    mapped_targets_seen: set[str] = set()
    for raw_col in raw_headers:
        norm_col = normalize_header(raw_col)
        if not norm_col:
            errors.append(
                ValidationErrorItem(
                    code="EMPTY_HEADER",
                    field=None,
                    message="File contains an empty column header.",
                )
            )
            continue

        if norm_col in seen_normalized:
            errors.append(
                ValidationErrorItem(
                    code="DUPLICATE_HEADER",
                    field=norm_col,
                    message=f"Duplicate column header '{norm_col}' detected.",
                )
            )
            continue
        seen_normalized[norm_col] = raw_col

        if norm_col in explicit_overrides:
            canonical = explicit_overrides[norm_col]
        elif norm_col in schema.fields:
            canonical = norm_col
        elif norm_col in schema.explicit_aliases:
            canonical = schema.explicit_aliases[norm_col]
        else:
            unexpected.append(norm_col)
            continue

        if canonical in mapped_targets_seen:
            errors.append(
                ValidationErrorItem(
                    code="AMBIGUOUS_COLUMN_MAPPING",
                    field=canonical,
                    message=f"Multiple columns map to canonical field '{canonical}'.",
                )
            )
            continue
        mapped_targets_seen.add(canonical)
        mapped[raw_col] = canonical

    missing = sorted(schema.required_columns - mapped_targets_seen)
    for col in missing:
        errors.append(
            ValidationErrorItem(
                code="MISSING_REQUIRED_COLUMN",
                field=col,
                message=f"Required column '{col}' is missing.",
            )
        )

    return HeaderValidationResult(
        is_valid=len(errors) == 0,
        raw_headers=tuple(raw_headers),
        mapped_headers=mapped,
        unexpected_columns=tuple(unexpected),
        errors=tuple(errors),
    )


def _validate_single_field(
    spec: FieldSpec,
    raw_value: Any,
    *,
    country_hint: str | None,
) -> tuple[Any, ValidationErrorItem | None]:
    cleaned = clean_string(raw_value)
    if cleaned is None:
        if spec.required or not spec.nullable:
            return None, ValidationErrorItem(
                code="REQUIRED_FIELD_MISSING",
                field=spec.name,
                message=f"Required field '{spec.name}' is missing or blank.",
            )
        return None, None

    if spec.max_length is not None and len(cleaned) > spec.max_length:
        return None, ValidationErrorItem(
            code="FIELD_TOO_LONG",
            field=spec.name,
            message=f"Field '{spec.name}' exceeds maximum length of {spec.max_length}.",
        )

    try:
        if spec.field_type == "string":
            if spec.name == "country_code":
                upper = cleaned.upper()
                if len(upper) != 2 or not upper.isalpha():
                    raise ValueError("country_code must be a 2-letter ISO code.")
                return upper, None
            return cleaned, None
        if spec.field_type == "email":
            return normalize_email(cleaned), None
        if spec.field_type == "phone":
            return normalize_phone(cleaned, country_code=country_hint), None
        if spec.field_type == "currency":
            return normalize_currency(cleaned), None
        if spec.field_type == "decimal":
            dec = normalize_decimal(cleaned, allow_negative=spec.allow_negative)
            return str(dec) if dec is not None else None, None
        if spec.field_type == "integer":
            return normalize_integer(cleaned, min_value=spec.min_value), None
        if spec.field_type == "datetime":
            return normalize_datetime_utc(cleaned), None
        if spec.field_type == "enum":
            low = cleaned.lower()
            if low not in spec.allowed_values:
                allowed = ", ".join(sorted(spec.allowed_values))
                raise ValueError(f"Value must be one of: {allowed}.")
            return low, None
    except ValueError as exc:
        return None, ValidationErrorItem(
            code=f"INVALID_{spec.field_type.upper()}",
            field=spec.name,
            message=str(exc),
        )


def validate_and_normalize_row(
    *,
    row_number: int,
    raw_values: dict[str, Any],
    mapped_headers: dict[str, str],
    schema: DatasetSchema,
) -> RowValidationResult:
    """Validate and normalize one row, collecting all field errors rather than stopping at first."""
    errors: list[ValidationErrorItem] = []

    mismatch = raw_values.get("__column_count_mismatch__")
    if mismatch is not None:
        errors.append(
            ValidationErrorItem(
                code="COLUMN_COUNT_MISMATCH",
                field=None,
                message=f"Row column count mismatch ({mismatch}).",
            )
        )

    canonical_raw: dict[str, Any] = {}
    for raw_col, canonical_name in mapped_headers.items():
        canonical_raw[canonical_name] = raw_values.get(raw_col)

    # Extract optional country hint before phone normalization.
    country_hint = clean_string(canonical_raw.get("country_code"))

    normalized: dict[str, Any] = {}
    for field_name, spec in schema.fields.items():
        raw_val = canonical_raw.get(field_name)
        norm_val, err = _validate_single_field(spec, raw_val, country_hint=country_hint)
        if err is not None:
            errors.append(err)
        elif norm_val is not None:
            normalized[field_name] = norm_val

    status = "failed" if errors else "valid"
    return RowValidationResult(
        row_number=row_number,
        status=status,
        normalized_values=normalized,
        errors=errors,
    )
