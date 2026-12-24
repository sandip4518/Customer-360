"""Unit tests for Phase 4 identifier normalization, conflict detection, and match priority."""

from __future__ import annotations

import uuid

import pytest

from app.services.identity_resolution.identifier_matcher import (
    CandidateLookupResult,
    IdentifierMatchHit,
)
from app.services.identity_resolution.match_evaluator import (
    ResolutionOutcome,
    evaluate_match,
)
from app.services.identity_resolution.normalizers import (
    derive_display_name,
    normalize_customer_email,
    normalize_customer_phone,
    normalize_external_id,
    normalize_name_for_comparison,
)


def _hit(
    cid: uuid.UUID,
    ident_type: str,
    val: str,
    *,
    is_verified: bool = True,
    traversed: bool = False,
) -> IdentifierMatchHit:
    return IdentifierMatchHit(
        customer_id=cid,
        original_customer_id=cid,
        identifier_id=uuid.uuid4(),
        identifier_type=ident_type,
        normalized_value=val,
        is_verified=is_verified,
        traversed_merge=traversed,
    )


def _empty_candidates(**overrides: object) -> CandidateLookupResult:
    kwargs: dict[str, object] = {
        "external_id_hits": (),
        "verified_email_hits": (),
        "unverified_email_hits": (),
        "verified_phone_hits": (),
        "unverified_phone_hits": (),
        "name_only_customer_ids": (),
    }
    kwargs.update(overrides)
    return CandidateLookupResult(**kwargs)  # type: ignore[arg-type]


@pytest.mark.unit
def test_email_normalization_preserves_gmail_dots_and_plus() -> None:
    res = normalize_customer_email("  Alice.Smith+promo@Gmail.COM  ", is_verified=False)
    assert res is not None
    assert res.normalized_value == "alice.smith+promo@gmail.com"
    assert res.raw_value == "  Alice.Smith+promo@Gmail.COM  "
    assert res.is_verified is False
    assert res.verification_provenance is None

    ver = normalize_customer_email(
        "bob@example.org", is_verified=True, verification_provenance="oauth_verified"
    )
    assert ver is not None
    assert ver.is_verified is True
    assert ver.verification_provenance == "oauth_verified"

    assert normalize_customer_email("   ") is None
    with pytest.raises(ValueError):
        normalize_customer_email("not-an-email")


@pytest.mark.unit
def test_phone_normalization_e164_unambiguity_and_non_indian_numbers() -> None:
    # Explicit E.164 UK number -> unambiguous.
    uk = normalize_customer_phone("+44 20 7946 0192", is_verified=True)
    assert uk is not None
    assert uk.normalized_value == "+442079460192"
    assert uk.is_unambiguous is True

    # US with explicit country hint -> unambiguous E.164.
    us = normalize_customer_phone("(415) 555-0101", country_code="US", is_verified=True)
    assert us is not None
    assert us.normalized_value == "+14155550101"
    assert us.is_unambiguous is True

    # No '+' and no country hint -> must NOT assume Indian +91 and must be flagged ambiguous.
    local_only = normalize_customer_phone("9876543210", is_verified=True)
    assert local_only is not None
    assert local_only.normalized_value == "9876543210"
    assert local_only.is_unambiguous is False

    # Short/incomplete number rejected.
    with pytest.raises(ValueError):
        normalize_customer_phone("12345")

    assert normalize_customer_phone("") is None


@pytest.mark.unit
def test_external_id_and_unicode_name_normalization() -> None:
    ext = normalize_external_id("  cus_AbC123  ")
    assert ext is not None
    # Preserves case!
    assert ext.normalized_value == "cus_AbC123"
    assert normalize_external_id("   ") is None

    assert normalize_name_for_comparison("  José   García  ") == "josé garcía"
    assert derive_display_name(None, "Priya", "Nair") == "Priya Nair"
    assert derive_display_name(None, None, None) is None


@pytest.mark.unit
def test_evaluate_match_strict_priority_and_conflicts() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()

    # No matches -> NEW_CUSTOMER_CREATED
    d0 = evaluate_match(_empty_candidates())
    assert d0.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED

    # Priority 1: exact external_id
    d1 = evaluate_match(_empty_candidates(external_id_hits=(_hit(a, "external_id", "EXT-1"),)))
    assert d1.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
    assert d1.match_priority == 1
    assert d1.match_method == "exact_external_id"
    assert d1.matched_customer_id == a

    # Priority 2: verified email
    d2 = evaluate_match(_empty_candidates(verified_email_hits=(_hit(a, "email", "a@ex.com"),)))
    assert d2.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
    assert d2.match_priority == 2
    assert d2.match_method == "normalized_email"

    # Priority 3: verified unambiguous phone
    d3 = evaluate_match(_empty_candidates(verified_phone_hits=(_hit(a, "phone", "+14155550101"),)))
    assert d3.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
    assert d3.match_priority == 3
    assert d3.match_method == "normalized_phone"

    # Unverified email -> NEVER auto-match!
    du = evaluate_match(
        _empty_candidates(unverified_email_hits=(_hit(a, "email", "a@ex.com", is_verified=False),))
    )
    assert du.outcome == ResolutionOutcome.REVIEW_REQUIRED
    assert du.review_type == "shared_unverified_contact"

    # Name-only -> NEVER auto-merge!
    dn = evaluate_match(_empty_candidates(name_only_customer_ids=(a,)))
    assert dn.outcome == ResolutionOutcome.REVIEW_REQUIRED
    assert dn.review_type == "name_similarity"

    # Strong external_id A + verified email B -> critical conflict!
    dc1 = evaluate_match(
        _empty_candidates(
            external_id_hits=(_hit(a, "external_id", "EXT-1"),),
            verified_email_hits=(_hit(b, "email", "b@ex.com"),),
        )
    )
    assert dc1.outcome == ResolutionOutcome.REVIEW_REQUIRED
    assert dc1.review_type == "external_id_conflict"
    assert dc1.review_priority == "critical"

    # Strong external_id A + unverified email B -> identifier conflict!
    dc2 = evaluate_match(
        _empty_candidates(
            external_id_hits=(_hit(a, "external_id", "EXT-1"),),
            unverified_email_hits=(_hit(b, "email", "b@ex.com", is_verified=False),),
        )
    )
    assert dc2.outcome == ResolutionOutcome.REVIEW_REQUIRED
    assert dc2.review_type == "identifier_conflict"
    assert dc2.review_priority == "high"

    # Multiple verified email candidates -> multi_candidate!
    dm = evaluate_match(
        _empty_candidates(
            verified_email_hits=(
                _hit(a, "email", "a@ex.com"),
                _hit(b, "email", "a@ex.com"),
            )
        )
    )
    assert dm.outcome == ResolutionOutcome.REVIEW_REQUIRED
    assert dm.review_type == "multi_candidate"
