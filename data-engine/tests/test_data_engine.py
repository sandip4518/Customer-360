"""Unit tests for the reusable c360_data_engine ETL package."""

from __future__ import annotations

import zipfile
from pathlib import Path

import openpyxl
import pytest
from c360_data_engine.ingestion.file_inspector import (
    FileInspectionError,
    inspect_file,
    sanitize_display_filename,
)
from c360_data_engine.ingestion.file_parser import (
    FileParseError,
    extract_headers,
    iter_file_chunks,
)
from c360_data_engine.quality.summary import QualitySummaryBuilder
from c360_data_engine.transformation.normalization import (
    normalize_currency,
    normalize_datetime_utc,
    normalize_decimal,
    normalize_email,
    normalize_header,
    normalize_integer,
    normalize_phone,
)
from c360_data_engine.transformation.transformation import transform_record
from c360_data_engine.validation.schema_registry import get_dataset_schema
from c360_data_engine.validation.validation_engine import (
    validate_and_normalize_row,
    validate_headers,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_sanitize_filename_blocks_traversal() -> None:
    assert sanitize_display_filename("customers valid.csv") == "customers valid.csv"
    for bad in ("../secret.csv", "a\\b\\c.csv", "", "foo\x00.csv"):
        with pytest.raises(FileInspectionError):
            sanitize_display_filename(bad)


def test_inspect_valid_csv_and_xlsx_fixtures() -> None:
    csv_info = inspect_file(
        FIXTURES / "customers_valid.csv",
        original_filename="customers_valid.csv",
        content_type="text/csv",
        max_file_size_bytes=10 * 1024 * 1024,
    )
    assert csv_info.file_format == "csv"
    assert csv_info.encoding == "utf-8-sig"

    with pytest.raises(FileInspectionError) as multi:
        inspect_file(
            FIXTURES / "mixed_quality.xlsx",
            original_filename="mixed_quality.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            max_file_size_bytes=10 * 1024 * 1024,
        )
    assert multi.value.code == "MULTIPLE_WORKSHEETS"

    xlsx_info = inspect_file(
        FIXTURES / "mixed_quality.xlsx",
        original_filename="mixed_quality.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        max_file_size_bytes=10 * 1024 * 1024,
        requested_worksheet="customers_mixed",
    )
    assert xlsx_info.selected_worksheet == "customers_mixed"


def test_inspect_rejects_bad_encoding_macro_and_zip_bomb(tmp_path: Path) -> None:
    bad_enc = tmp_path / "bad.csv"
    bad_enc.write_bytes(b"external_id,name\n1,\xff\xfe\n")
    with pytest.raises(FileInspectionError) as exc:
        inspect_file(
            bad_enc,
            original_filename="bad.csv",
            content_type="text/csv",
            max_file_size_bytes=1024 * 1024,
        )
    assert exc.value.code == "INVALID_ENCODING"

    # Macro-enabled workbook disguised as .xlsx
    fake_macro = tmp_path / "macro.xlsx"
    with zipfile.ZipFile(fake_macro, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/vbaProject.bin", b"macro-bytes")
    with pytest.raises(FileInspectionError) as macro_exc:
        inspect_file(
            fake_macro,
            original_filename="macro.xlsx",
            content_type="application/zip",
            max_file_size_bytes=1024 * 1024,
        )
    assert macro_exc.value.code == "UNSUPPORTED_FILE_TYPE"

    # ZIP expansion ratio bomb guard
    bomb = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", "A" * 500_000)
    with pytest.raises(FileInspectionError) as bomb_exc:
        inspect_file(
            bomb,
            original_filename="bomb.xlsx",
            content_type="application/zip",
            max_file_size_bytes=10 * 1024 * 1024,
            max_xlsx_uncompressed_bytes=100_000,
        )
    assert bomb_exc.value.code == "XLSX_EXPANSION_LIMIT"


def test_header_validation_duplicates_empties_and_aliases() -> None:
    schema = get_dataset_schema("customers")
    ok = validate_headers(["Customer ID", "email_address", "extra_field"], schema)
    assert ok.is_valid
    assert ok.mapped_headers["Customer ID"] == "external_id"
    assert ok.mapped_headers["email_address"] == "email"
    assert ok.unexpected_columns == ("extra_field",)

    bad = validate_headers(["email", "EMAIL", ""], schema)
    assert not bad.is_valid
    codes = {e.code for e in bad.errors}
    assert "DUPLICATE_HEADER" in codes
    assert "EMPTY_HEADER" in codes
    assert "MISSING_REQUIRED_COLUMN" in codes

    bad_map = validate_headers(["col_a"], schema, column_mapping={"col_a": "nonexistent"})
    assert not bad_map.is_valid
    assert bad_map.errors[0].code == "INVALID_COLUMN_MAPPING"


def test_normalization_rules() -> None:
    assert normalize_header("  First-Name  ") == "first_name"
    assert normalize_email("  Alice@EXAMPLE.com ") == "alice@example.com"
    assert normalize_phone("98765 43210", country_code="IN") == "+919876543210"
    assert normalize_phone("4155550199", country_code=None) == "4155550199"
    assert normalize_currency(" inr ") == "INR"
    assert str(normalize_decimal("1,234.5")) == "1234.50"
    assert normalize_integer("3.0", min_value=1) == 3
    assert normalize_datetime_utc("2026-01-10") == "2026-01-10T00:00:00+00:00"

    with pytest.raises(ValueError):
        normalize_decimal("-5.00", allow_negative=False)
    with pytest.raises(ValueError):
        normalize_currency("US")
    with pytest.raises(ValueError):
        normalize_integer("2.5")


def test_row_validation_collects_multiple_errors_and_transforms() -> None:
    schema = get_dataset_schema("customers")
    headers = validate_headers(
        ["external_id", "email", "phone", "country_code", "created_at"], schema
    )
    bad = validate_and_normalize_row(
        row_number=2,
        raw_values={
            "external_id": "",
            "email": "bad@@email",
            "phone": "12",
            "country_code": "US",
            "created_at": "invalid",
        },
        mapped_headers=headers.mapped_headers,
        schema=schema,
    )
    assert bad.status == "failed"
    assert len(bad.errors) == 4

    good = validate_and_normalize_row(
        row_number=3,
        raw_values={
            "external_id": "C-1",
            "email": "OK@example.com",
            "phone": "9876543210",
            "country_code": "IN",
            "created_at": "2026-01-15T12:00:00Z",
        },
        mapped_headers=headers.mapped_headers,
        schema=schema,
    )
    assert good.status == "valid"
    rec_hash, doc = transform_record(
        normalized_values=good.normalized_values, schema=schema, source_row_number=3
    )
    assert len(rec_hash) == 64
    assert doc["attributes"]["phone"] == "+919876543210"
    assert doc["attributes"]["email"] == "ok@example.com"


def test_chunked_parser_row_limit_and_summary(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["external_id", "full_name"])
    for i in range(5):
        ws.append([f"ID-{i}", f"User {i}"])
    p = tmp_path / "limit.xlsx"
    wb.save(p)
    wb.close()

    headers = extract_headers(p, file_format="xlsx", worksheet_name=ws.title)
    with pytest.raises(FileParseError) as exc:
        list(
            iter_file_chunks(
                p,
                file_format="xlsx",
                headers=headers,
                chunk_size=2,
                max_rows=3,
                worksheet_name=ws.title,
            )
        )
    assert exc.value.code == "ROW_LIMIT_EXCEEDED"

    summary = QualitySummaryBuilder(total_rows=3, valid_rows=2, invalid_rows=1)
    assert summary.to_dict()["error_categories"]["file_errors"] == 0
    assert "No arbitrary composite score" in summary.to_dict()["methodology"]
