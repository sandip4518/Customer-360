"""Streaming CSV and read-only XLSX chunked extractors preserving 1-based row numbers."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl

from c360_data_engine.ingestion.file_inspector import FileFormat


class FileParseError(Exception):
    """Raised when a file cannot be parsed structurally."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class RawRow:
    """Single source row paired with its original 1-based row number in the file."""

    row_number: int
    values: dict[str, Any]


def _cell_to_json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bool, int, float)):
        return value
    return str(value)


def extract_headers_csv(file_path: Path, encoding: str) -> list[str]:
    """Read only the header row of a CSV file."""
    try:
        with file_path.open("r", encoding=encoding, newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
    except csv.Error as exc:
        raise FileParseError("MALFORMED_CSV", f"Malformed CSV header: {exc}") from exc
    if header is None:
        raise FileParseError("EMPTY_FILE", "CSV file contains no header row.")
    return [str(col) for col in header]


def iter_csv_chunks(
    file_path: Path,
    *,
    encoding: str,
    headers: list[str],
    chunk_size: int,
    max_rows: int,
) -> Iterator[list[RawRow]]:
    """Stream CSV data rows in bounded chunks (row 1 is header; data starts at row 2)."""
    chunk: list[RawRow] = []
    seen_data_rows = 0
    expected_len = len(headers)

    try:
        with file_path.open("r", encoding=encoding, newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)  # skip header row
            for line_num, cells in enumerate(reader, start=2):
                # Skip strictly empty trailing lines.
                if not cells or (len(cells) == 1 and cells[0].strip() == ""):
                    continue
                seen_data_rows += 1
                if seen_data_rows > max_rows:
                    raise FileParseError(
                        "ROW_LIMIT_EXCEEDED",
                        f"File exceeds maximum allowed limit of {max_rows} data rows.",
                    )
                if len(cells) != expected_len:
                    # Capture mismatch explicitly for row-level error reporting instead of dropping.
                    row_dict = {
                        headers[i]: (cells[i] if i < len(cells) else None)
                        for i in range(expected_len)
                    }
                    row_dict["__column_count_mismatch__"] = (
                        f"expected {expected_len}, got {len(cells)}"
                    )
                else:
                    row_dict = {headers[i]: cells[i] for i in range(expected_len)}
                chunk.append(RawRow(row_number=line_num, values=row_dict))
                if len(chunk) >= chunk_size:
                    yield chunk
                    chunk = []
    except csv.Error as exc:
        raise FileParseError("MALFORMED_CSV", f"Malformed CSV content: {exc}") from exc

    if chunk:
        yield chunk


def extract_headers_xlsx(file_path: Path, worksheet_name: str) -> list[str]:
    """Read only the header row of the selected XLSX worksheet in read-only streaming mode."""
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        ws = wb[worksheet_name]
        rows = ws.iter_rows(min_row=1, max_row=1, values_only=True)
        header = next(rows, None)
    except Exception as exc:
        raise FileParseError("MALFORMED_XLSX", "Unable to read XLSX header row.") from exc
    finally:
        wb.close()
    if header is None:
        raise FileParseError("EMPTY_FILE", "Selected XLSX worksheet contains no header row.")
    return ["" if col is None else str(col) for col in header]


def iter_xlsx_chunks(
    file_path: Path,
    *,
    worksheet_name: str,
    headers: list[str],
    chunk_size: int,
    max_rows: int,
) -> Iterator[list[RawRow]]:
    """Stream XLSX data rows in bounded chunks using openpyxl read-only mode.

    Note: openpyxl read_only mode streams XML rows sequentially without loading
    the entire sheet into a cell object matrix, though zipfile random access
    keeps modest decompression buffers in memory.
    """
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    chunk: list[RawRow] = []
    seen_data_rows = 0
    expected_len = len(headers)
    try:
        ws = wb[worksheet_name]
        for row_num, cells in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if cells is None or all(c is None or str(c).strip() == "" for c in cells):
                continue
            seen_data_rows += 1
            if seen_data_rows > max_rows:
                raise FileParseError(
                    "ROW_LIMIT_EXCEEDED",
                    f"File exceeds maximum allowed limit of {max_rows} data rows.",
                )
            row_dict = {
                headers[i]: _cell_to_json_safe(cells[i] if i < len(cells) else None)
                for i in range(expected_len)
            }
            chunk.append(RawRow(row_number=row_num, values=row_dict))
            if len(chunk) >= chunk_size:
                yield chunk
                chunk = []
    finally:
        wb.close()

    if chunk:
        yield chunk


def extract_headers(
    file_path: Path,
    *,
    file_format: FileFormat,
    encoding: str | None = None,
    worksheet_name: str | None = None,
) -> list[str]:
    if file_format == "csv":
        return extract_headers_csv(file_path, encoding or "utf-8")
    if not worksheet_name:
        raise FileParseError("WORKSHEET_REQUIRED", "Worksheet name is required for XLSX parsing.")
    return extract_headers_xlsx(file_path, worksheet_name)


def iter_file_chunks(
    file_path: Path,
    *,
    file_format: FileFormat,
    headers: list[str],
    chunk_size: int,
    max_rows: int,
    encoding: str | None = None,
    worksheet_name: str | None = None,
) -> Iterator[list[RawRow]]:
    if file_format == "csv":
        return iter_csv_chunks(
            file_path,
            encoding=encoding or "utf-8",
            headers=headers,
            chunk_size=chunk_size,
            max_rows=max_rows,
        )
    if not worksheet_name:
        raise FileParseError("WORKSHEET_REQUIRED", "Worksheet name is required for XLSX parsing.")
    return iter_xlsx_chunks(
        file_path,
        worksheet_name=worksheet_name,
        headers=headers,
        chunk_size=chunk_size,
        max_rows=max_rows,
    )
