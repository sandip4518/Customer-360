"""Identifier normalization reusing c360_data_engine (no duplicate normalization logic).

Security & Accuracy Rules:
- External IDs: trim whitespace only; preserve case (CRM/Stripe IDs may be case-sensitive).
- Emails: trim + lowercase + syntactic check only. NO Gmail dot/plus stripping.
- Phones: reuse c360_data_engine.normalize_phone. Track whether result is unambiguous E.164
  (requires '+' prefix or explicit known country_code hint; never assumes Indian '+91').
- Names: trim and collapse internal whitespace for comparison only (never used for auto-merge).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from c360_data_engine.transformation.normalization import (
    clean_string,
    normalize_email,
    normalize_phone,
)

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class NormalizedIdentifier:
    """Normalized representation preserving original raw value and verification metadata."""

    identifier_type: str  # "external_id" | "email" | "phone"
    raw_value: str
    normalized_value: str
    is_verified: bool
    verification_provenance: str | None
    is_unambiguous: bool = True
    country_code: str | None = None


@dataclass(frozen=True, slots=True)
class IncomingCustomerData:
    """Validated incoming customer record entering the identity resolution engine."""

    external_id: str | None = None
    source_system_id: str | None = None
    full_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    email_verified: bool = False
    email_verification_provenance: str | None = None
    phone: str | None = None
    phone_verified: bool = False
    phone_verification_provenance: str | None = None
    country_code: str | None = None
    city: str | None = None
    first_seen_at: str | None = None


def normalize_external_id(value: object) -> NormalizedIdentifier | None:
    """Trim whitespace and preserve case for exact source-scoped external ID matching."""
    text = clean_string(value)
    if text is None:
        return None
    if len(text) > 120:
        raise ValueError("external_id exceeds maximum length of 120 characters.")
    return NormalizedIdentifier(
        identifier_type="external_id",
        raw_value=str(value),
        normalized_value=text,
        is_verified=False,
        verification_provenance=None,
        is_unambiguous=True,
    )


def normalize_customer_email(
    value: object,
    *,
    is_verified: bool = False,
    verification_provenance: str | None = None,
) -> NormalizedIdentifier | None:
    """Trim + lowercase email via c360_data_engine without provider-specific stripping."""
    cleaned = clean_string(value)
    if cleaned is None:
        return None
    normalized = normalize_email(cleaned)
    if normalized is None:
        return None
    prov = (
        verification_provenance.strip()[:60] if (is_verified and verification_provenance) else None
    )
    if is_verified and prov is None:
        prov = "explicitly_verified"
    return NormalizedIdentifier(
        identifier_type="email",
        raw_value=str(value),
        normalized_value=normalized,
        is_verified=is_verified,
        verification_provenance=prov,
        is_unambiguous=True,
    )


def normalize_customer_phone(
    value: object,
    *,
    country_code: str | None = None,
    is_verified: bool = False,
    verification_provenance: str | None = None,
) -> NormalizedIdentifier | None:
    """Normalize phone via c360_data_engine and explicitly flag E.164 unambiguity.

    A phone is considered unambiguous for Priority 3 deterministic matching ONLY when:
    - Normalized value starts with '+' (E.164 from explicit '+' or known country_code hint)
    - Digit count after '+' is between 8 and 15 (ITU-T E.164; rejects short/incomplete numbers).
    """
    cleaned = clean_string(value)
    if cleaned is None:
        return None
    cc = clean_string(country_code)
    cc_upper = cc.upper() if cc else None
    if cc_upper is not None and (len(cc_upper) != 2 or not cc_upper.isalpha()):
        cc_upper = None

    normalized = normalize_phone(cleaned, country_code=cc_upper)
    if normalized is None:
        return None

    digit_count = len(normalized.lstrip("+"))
    is_unambiguous = normalized.startswith("+") and 8 <= digit_count <= 15

    prov = (
        verification_provenance.strip()[:60] if (is_verified and verification_provenance) else None
    )
    if is_verified and prov is None:
        prov = "explicitly_verified"
    return NormalizedIdentifier(
        identifier_type="phone",
        raw_value=str(value),
        normalized_value=normalized,
        is_verified=is_verified,
        verification_provenance=prov,
        is_unambiguous=is_unambiguous,
        country_code=cc_upper,
    )


def normalize_name_for_comparison(value: str | None) -> str | None:
    """Lowercase + whitespace-collapse name strictly for manual-review candidate detection."""
    cleaned = clean_string(value)
    if cleaned is None:
        return None
    return _WS_RE.sub(" ", cleaned.lower())


def derive_display_name(
    full_name: str | None, first_name: str | None, last_name: str | None
) -> str | None:
    """Return trimmed full_name, or join first_name and last_name if provided."""
    cleaned_full = clean_string(full_name)
    if cleaned_full:
        return cleaned_full[:200]
    parts = [p for p in (clean_string(first_name), clean_string(last_name)) if p]
    if parts:
        return " ".join(parts)[:200]
    return None
