"""Pure explainable identity-resolution decision evaluator (zero side effects)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.services.identity_resolution.conflict_detector import detect_conflicts
from app.services.identity_resolution.identifier_matcher import CandidateLookupResult


class ResolutionOutcome(StrEnum):
    """Explicit outcomes emitted by deterministic identity resolution."""

    MATCHED_EXISTING_CUSTOMER = "MATCHED_EXISTING_CUSTOMER"
    NEW_CUSTOMER_CREATED = "NEW_CUSTOMER_CREATED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED_INVALID_RECORD = "REJECTED_INVALID_RECORD"


@dataclass(frozen=True, slots=True)
class ResolutionDecision:
    """Explainable decision record capturing exact rule, rationale, and conflict evidence."""

    outcome: ResolutionOutcome
    matched_customer_id: uuid.UUID | None = None
    match_method: str | None = None
    match_priority: int | None = None  # 1=external_id, 2=verified_email, 3=verified_phone, 4=review
    matched_identifier_type: str | None = None
    confidence_score: Decimal = Decimal("0.0000")
    review_type: str | None = None
    review_priority: str = "medium"
    primary_candidate_id: uuid.UUID | None = None
    secondary_candidate_id: uuid.UUID | None = None
    all_candidate_ids: tuple[uuid.UUID, ...] = ()
    traversed_merge: bool = False
    reasons: dict[str, object] = field(default_factory=dict)
    conflict_details: dict[str, object] = field(default_factory=dict)


def evaluate_match(candidates: CandidateLookupResult) -> ResolutionDecision:
    """Evaluate strict deterministic priority rules: P1 -> P2 -> P3 -> P4 Manual Review."""
    conflict = detect_conflicts(candidates)
    if conflict.has_conflict:
        cids = conflict.candidate_customer_ids
        return ResolutionDecision(
            outcome=ResolutionOutcome.REVIEW_REQUIRED,
            match_priority=4,
            confidence_score=Decimal("0.5000"),
            review_type=conflict.conflict_type or "identifier_conflict",
            review_priority=conflict.priority,
            primary_candidate_id=cids[0],
            secondary_candidate_id=cids[1] if len(cids) > 1 else None,
            all_candidate_ids=cids,
            reasons={
                "rule": "conflict_detected",
                "summary": conflict.details.get("reason", "Conflicting identity candidates."),
            },
            conflict_details=conflict.details,
        )

    # Priority 1: Exact external_id within (org_id, source_system_id).
    if len(candidates.external_id_hits) == 1:
        hit = candidates.external_id_hits[0]
        return ResolutionDecision(
            outcome=ResolutionOutcome.MATCHED_EXISTING_CUSTOMER,
            matched_customer_id=hit.customer_id,
            match_method="exact_external_id",
            match_priority=1,
            matched_identifier_type="external_id",
            confidence_score=Decimal("1.0000"),
            traversed_merge=hit.traversed_merge,
            reasons={
                "rule": "priority_1_external_id",
                "summary": "Exact match on source-scoped external_id.",
                "traversed_merge": hit.traversed_merge,
            },
        )

    # Priority 2: Verified normalized email (BOTH sides verified).
    if len(candidates.verified_email_hits) == 1:
        hit = candidates.verified_email_hits[0]
        return ResolutionDecision(
            outcome=ResolutionOutcome.MATCHED_EXISTING_CUSTOMER,
            matched_customer_id=hit.customer_id,
            match_method="normalized_email",
            match_priority=2,
            matched_identifier_type="email",
            confidence_score=Decimal("0.9800"),
            traversed_merge=hit.traversed_merge,
            reasons={
                "rule": "priority_2_verified_email",
                "summary": "Exact match on verified normalized email.",
                "traversed_merge": hit.traversed_merge,
            },
        )

    # Priority 3: Verified unambiguous E.164 phone (BOTH sides verified + E.164 unambiguous).
    if len(candidates.verified_phone_hits) == 1:
        hit = candidates.verified_phone_hits[0]
        return ResolutionDecision(
            outcome=ResolutionOutcome.MATCHED_EXISTING_CUSTOMER,
            matched_customer_id=hit.customer_id,
            match_method="normalized_phone",
            match_priority=3,
            matched_identifier_type="phone",
            confidence_score=Decimal("0.9500"),
            traversed_merge=hit.traversed_merge,
            reasons={
                "rule": "priority_3_verified_phone",
                "summary": "Exact match on verified unambiguous E.164 phone.",
                "traversed_merge": hit.traversed_merge,
            },
        )

    # Priority 4a: Unverified email/phone matches an existing customer -> NEVER auto-match!
    unver_hits = candidates.unverified_email_hits or candidates.unverified_phone_hits
    if unver_hits:
        first_hit = unver_hits[0]
        matched_type = first_hit.identifier_type
        return ResolutionDecision(
            outcome=ResolutionOutcome.REVIEW_REQUIRED,
            match_priority=4,
            matched_identifier_type=matched_type,
            confidence_score=Decimal("0.6000"),
            review_type="shared_unverified_contact",
            review_priority="medium",
            primary_candidate_id=first_hit.customer_id,
            all_candidate_ids=(first_hit.customer_id,),
            reasons={
                "rule": "priority_4_unverified_contact",
                "summary": (
                    f"Shared {matched_type} cannot be auto-matched without verification evidence."
                ),
            },
            conflict_details={
                "identifier_type": matched_type,
                "reason": "Insufficient verification evidence for automatic match.",
            },
        )

    # Priority 4b: Exact normalized name match ONLY -> NEVER auto-merge or auto-match!
    if candidates.name_only_customer_ids:
        cids = candidates.name_only_customer_ids
        return ResolutionDecision(
            outcome=ResolutionOutcome.REVIEW_REQUIRED,
            match_priority=4,
            confidence_score=Decimal("0.2500"),
            review_type="name_similarity",
            review_priority="low",
            primary_candidate_id=cids[0],
            secondary_candidate_id=cids[1] if len(cids) > 1 else None,
            all_candidate_ids=cids,
            reasons={
                "rule": "priority_4_name_only",
                "summary": (
                    "Exact name match detected without matching identifiers; "
                    "automatic merge is strictly prohibited."
                ),
            },
            conflict_details={
                "matched_on": "full_name_only",
                "candidate_count": len(cids),
            },
        )

    # No matches or conflicts -> safe to create a new unified customer.
    return ResolutionDecision(
        outcome=ResolutionOutcome.NEW_CUSTOMER_CREATED,
        confidence_score=Decimal("1.0000"),
        reasons={
            "rule": "no_existing_match",
            "summary": "No matching identifier or name candidate found within organization.",
        },
    )
