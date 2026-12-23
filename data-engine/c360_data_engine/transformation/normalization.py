"""Deterministic field normalization helpers (non-destructive; never alters business meaning)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_HEADER_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_PHONE_DIGITS_RE = re.compile(r"\D+")

_COUNTRY_DIAL_CODES: dict[str, str] = {
    "US": "+1",
    "CA": "+1",
    "IN": "+91",
    "GB": "+44",
    "AU": "+61",
    "DE": "+49",
    "SG": "+65",
}

_SUPPORTED_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S%z",
    "%d-%m-%Y",
    "%Y/%m/%d",
)


def normalize_header(raw_header: str) -> str:
    """Trim whitespace, lowercase, and replace internal spaces/hyphens with underscores."""
    cleaned = _HEADER_WS_RE.sub("_", raw_header.strip().lower()).replace("-", "_")
    return cleaned.strip("_")


def clean_string(value: object) -> str | None:
    """Return stripped string or None when value represents empty/missing."""
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    return text


def normalize_email(value: object) -> str | None:
    """Trim and lowercase email; raise ValueError on invalid syntax."""
    text = clean_string(value)
    if text is None:
        return None
    lowered = text.lower()
    if len(lowered) > 255 or not _EMAIL_RE.match(lowered) or ".." in lowered:
        raise ValueError("Invalid email address format.")
    return lowered


def normalize_phone(value: object, *, country_code: str | None = None) -> str | None:
    """Normalize phone number conservatively to E.164 when country context is known.

    If no '+' prefix and no known country_code hint is provided, leaves digits unchanged
    rather than guessing a country code.
    """
    text = clean_string(value)
    if text is None:
        return None
    has_plus = text.startswith("+")
    digits = _PHONE_DIGITS_RE.sub("", text)
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits.")
    if has_plus:
        return f"+{digits}"
    cc = (country_code or "").strip().upper()
    dial = _COUNTRY_DIAL_CODES.get(cc)
    if dial is not None:
        if digits.startswith(dial.lstrip("+")) and len(digits) >= 11:
            return f"+{digits}"
        return f"{dial}{digits}"
    # No country context available: preserve digits without fabricating a country code.
    return digits


def normalize_currency(value: object) -> str | None:
    """Trim, uppercase, and validate 3-letter ISO 4217 currency code."""
    text = clean_string(value)
    if text is None:
        return None
    upper = text.upper()
    if not _CURRENCY_RE.match(upper):
        raise ValueError("Currency code must be a 3-letter uppercase ISO 4217 code.")
    return upper


def normalize_decimal(
    value: object,
    *,
    allow_negative: bool = False,
    quantize_places: str = "0.01",
) -> Decimal | None:
    """Parse exact Decimal money/numeric value (never float)."""
    text = clean_string(value)
    if text is None:
        return None
    cleaned = text.replace(",", "")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric/decimal value.") from exc
    if dec.is_nan() or dec.is_infinite():
        raise ValueError("Numeric value must be finite.")
    if not allow_negative and dec < Decimal("0"):
        raise ValueError("Negative values are not allowed for this field.")
    return dec.quantize(Decimal(quantize_places), rounding=ROUND_HALF_UP)


def normalize_integer(value: object, *, min_value: int | None = None) -> int | None:
    """Parse strict integer value."""
    text = clean_string(value)
    if text is None:
        return None
    try:
        # Reject floats like "2.5" while allowing clean "2" or "2.0" from Excel.
        dec = Decimal(text.replace(",", ""))
        if dec != dec.to_integral_value():
            raise ValueError("Value must be an integer.")
        parsed = int(dec)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid integer value.") from exc
    if min_value is not None and parsed < min_value:
        raise ValueError(f"Integer value must be >= {min_value}.")
    return parsed


def normalize_datetime_utc(value: object) -> str | None:
    """Parse supported date/timestamp formats and emit UTC-aware ISO 8601 string."""
    text = clean_string(value)
    if text is None:
        return None

    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    dt: datetime | None = None
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError:
        for fmt in _SUPPORTED_DATE_FORMATS:
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        raise ValueError("Invalid date/timestamp format (expected ISO 8601).")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()
