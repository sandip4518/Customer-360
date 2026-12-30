"""Safe file inspection: extension, MIME signal, magic bytes, encoding, and ZIP-bomb guards."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import openpyxl

FileFormat = Literal["csv", "xlsx"]

ALLOWED_EXTENSIONS: dict[str, FileFormat] = {
    ".csv": "csv",
    ".xlsx": "xlsx",
}

ALLOWED_MIME_SIGNALS: dict[FileFormat, frozenset[str]] = {
    "csv": frozenset(
        {
            "text/csv",
            "application/csv",
            "text/plain",
            "application/vnd.ms-excel",
            "application/octet-stream",
            "",
        }
    ),
    "xlsx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/zip",
            "application/octet-stream",
            "",
        }
    ),
}

_ZIP_MAGIC = b"PK\x03\x04"
_OLE_LEGACY_MAGIC = b"\xd0\xcf\x11\xe0"
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\- ]+")
_DANGEROUS_PARTS = ("..", "/", "\\", "\x00")


class FileInspectionError(Exception):
    """Raised when an uploaded file fails security or format inspection."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class InspectionResult:
    """Metadata produced after inspecting an uploaded file."""

    file_format: FileFormat
    sanitized_filename: str
    file_size_bytes: int
    encoding: str | None
    selected_worksheet: str | None
    available_worksheets: tuple[str, ...]


def sanitize_display_filename(raw_filename: str | None) -> str:
    """Validate against traversal patterns and return a safe display-only filename."""
    if not raw_filename or not raw_filename.strip():
        raise FileInspectionError("INVALID_FILENAME", "Uploaded filename must not be empty.")
    stripped = raw_filename.strip()
    if any(part in stripped for part in _DANGEROUS_PARTS):
        raise FileInspectionError(
            "INVALID_FILENAME", "Filename contains disallowed path characters."
        )
    # Remove unsafe symbols and bound length (never used directly as a storage path).
    cleaned = _SAFE_FILENAME_RE.sub("_", Path(stripped).name).strip(" .")
    if not cleaned:
        raise FileInspectionError("INVALID_FILENAME", "Uploaded filename is invalid.")
    return cleaned[:255]


def inspect_extension(filename: str) -> FileFormat:
    """Allowlist .csv and .xlsx only (rejects .xlsm, .xls, executables, scripts, etc.)."""
    ext = Path(filename).suffix.lower()
    fmt = ALLOWED_EXTENSIONS.get(ext)
    if fmt is None:
        raise FileInspectionError(
            "UNSUPPORTED_FILE_TYPE",
            f"Unsupported file extension '{ext or '(none)'}'. Only .csv and .xlsx are allowed.",
            status_code=415,
        )
    return fmt


def validate_mime_signal(file_format: FileFormat, content_type: str | None) -> None:
    """Use browser MIME type as an additional signal (never sole trust)."""
    normalized = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized not in ALLOWED_MIME_SIGNALS[file_format]:
        raise FileInspectionError(
            "INVALID_CONTENT_TYPE",
            f"Content type '{normalized}' does not match expected {file_format.upper()} format.",
            status_code=415,
        )


def _check_csv_file(file_path: Path) -> str:
    """Verify non-binary CSV content across full file and UTF-8 / UTF-8-SIG encoding."""
    with file_path.open("rb") as fh:
        sample = fh.read(65536)
        if b"\x00" in sample:
            raise FileInspectionError(
                "MALFORMED_CSV", "Binary content detected inside CSV file.", status_code=400
            )
        if sample.startswith(_ZIP_MAGIC) or sample.startswith(_OLE_LEGACY_MAGIC):
            raise FileInspectionError(
                "FILE_SIGNATURE_MISMATCH",
                "File signature does not match CSV format.",
                status_code=415,
            )
        # Scan remaining chunks so embedded NUL bytes past 64 KiB are rejected (SEC-018).
        for chunk in iter(lambda: fh.read(65536), b""):
            if b"\x00" in chunk:
                raise FileInspectionError(
                    "MALFORMED_CSV", "Binary content detected inside CSV file.", status_code=400
                )
    encoding = "utf-8-sig" if sample.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        with file_path.open("r", encoding=encoding, newline="") as fh:
            for text_chunk in iter(lambda: fh.read(65536), ""):
                _ = text_chunk
    except UnicodeDecodeError as exc:
        raise FileInspectionError(
            "INVALID_ENCODING",
            "CSV file must be valid UTF-8 or UTF-8 with BOM.",
            status_code=400,
        ) from exc
    return encoding


def _check_xlsx_file(
    file_path: Path,
    *,
    requested_worksheet: str | None,
    max_uncompressed_bytes: int,
    max_compression_ratio: float,
    max_entries: int = 1000,
) -> tuple[str, tuple[str, ...]]:
    """Verify ZIP signature, guard against ZIP/XML expansion bombs, and validate worksheet."""
    with file_path.open("rb") as fh:
        header = fh.read(4)
    if header.startswith(_OLE_LEGACY_MAGIC):
        raise FileInspectionError(
            "UNSUPPORTED_FILE_TYPE",
            "Legacy binary .xls format is not supported. Convert to .xlsx.",
            status_code=415,
        )
    if header != _ZIP_MAGIC:
        raise FileInspectionError(
            "FILE_SIGNATURE_MISMATCH",
            "File content is not a valid XLSX archive.",
            status_code=415,
        )

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                raise FileInspectionError(
                    "XLSX_ENTRY_LIMIT",
                    f"XLSX archive exceeds maximum allowed entry count ({max_entries}).",
                    status_code=400,
                )
            names = [info.filename for info in infos]
            if "xl/workbook.xml" not in names or "[Content_Types].xml" not in names:
                raise FileInspectionError(
                    "MALFORMED_XLSX",
                    "ZIP archive is missing required XLSX workbook entries.",
                    status_code=400,
                )
            if any("vbaproject.bin" in name.lower() for name in names):
                raise FileInspectionError(
                    "UNSUPPORTED_FILE_TYPE",
                    "Macro-enabled Excel workbooks are not permitted.",
                    status_code=415,
                )
            total_uncompressed = 0
            total_compressed = 0
            for info in infos:
                if info.file_size > max_uncompressed_bytes:
                    raise FileInspectionError(
                        "XLSX_EXPANSION_LIMIT",
                        "XLSX archive entry exceeds maximum allowed uncompressed size.",
                        status_code=400,
                    )
                total_uncompressed += info.file_size
                total_compressed += max(info.compress_size, 1)
                if total_uncompressed > max_uncompressed_bytes:
                    raise FileInspectionError(
                        "XLSX_EXPANSION_LIMIT",
                        "XLSX archive exceeds maximum allowed uncompressed size.",
                        status_code=400,
                    )
            ratio = total_uncompressed / max(total_compressed, 1)
            if ratio > max_compression_ratio:
                raise FileInspectionError(
                    "XLSX_EXPANSION_LIMIT",
                    "XLSX archive compression ratio exceeds safe threshold.",
                    status_code=400,
                )
    except zipfile.BadZipFile as exc:
        raise FileInspectionError("MALFORMED_XLSX", "Corrupted XLSX archive.") from exc

    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    except Exception as exc:
        raise FileInspectionError("MALFORMED_XLSX", "Unable to read XLSX workbook.") from exc

    try:
        sheet_names = tuple(wb.sheetnames)
    finally:
        wb.close()

    if not sheet_names:
        raise FileInspectionError("EMPTY_FILE", "XLSX workbook contains no worksheets.")

    if requested_worksheet is not None and requested_worksheet.strip():
        target = requested_worksheet.strip()
        if target not in sheet_names:
            raise FileInspectionError(
                "WORKSHEET_NOT_FOUND",
                f"Worksheet '{target}' does not exist in workbook.",
                status_code=400,
            )
        return target, sheet_names

    if len(sheet_names) > 1:
        raise FileInspectionError(
            "MULTIPLE_WORKSHEETS",
            f"Workbook has {len(sheet_names)} worksheets; please specify 'worksheet_name'.",
            status_code=400,
        )
    return sheet_names[0], sheet_names


def inspect_file(
    file_path: Path,
    *,
    original_filename: str | None,
    content_type: str | None,
    max_file_size_bytes: int,
    requested_worksheet: str | None = None,
    max_xlsx_uncompressed_bytes: int = 100 * 1024 * 1024,
    max_xlsx_compression_ratio: float = 100.0,
    max_xlsx_entries: int = 1000,
) -> InspectionResult:
    """Perform complete file-level security and format inspection before parsing."""
    safe_name = sanitize_display_filename(original_filename)
    file_format = inspect_extension(safe_name)
    validate_mime_signal(file_format, content_type)

    size_bytes = file_path.stat().st_size
    if size_bytes == 0:
        raise FileInspectionError("EMPTY_FILE", "Uploaded file is empty.", status_code=400)
    if size_bytes > max_file_size_bytes:
        raise FileInspectionError(
            "FILE_TOO_LARGE",
            f"File exceeds maximum allowed size of {max_file_size_bytes} bytes.",
            status_code=413,
        )

    if file_format == "csv":
        encoding = _check_csv_file(file_path)
        return InspectionResult(
            file_format="csv",
            sanitized_filename=safe_name,
            file_size_bytes=size_bytes,
            encoding=encoding,
            selected_worksheet=None,
            available_worksheets=(),
        )

    worksheet, all_sheets = _check_xlsx_file(
        file_path,
        requested_worksheet=requested_worksheet,
        max_uncompressed_bytes=max_xlsx_uncompressed_bytes,
        max_compression_ratio=max_xlsx_compression_ratio,
        max_entries=max_xlsx_entries,
    )
    return InspectionResult(
        file_format="xlsx",
        sanitized_filename=safe_name,
        file_size_bytes=size_bytes,
        encoding=None,
        selected_worksheet=worksheet,
        available_worksheets=all_sheets,
    )
