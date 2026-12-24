"""Conflict detection for multi-candidate and cross-customer identifier collisions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.services.identity_resolution.identifier_matcher import CandidateLookupResult


@dataclass(frozen=True, slots=True)
class IdentityConflictReport:
    """Structured conflict analysis attached to explainable match decisions & review cases."""

    has_conflict: bool
    conflict_type: str | None
    priority: str  # "low" | "medium" | "high" | "critical"
    candidate_customer_ids: tuple[uuid.UUID, ...]
    details: dict[str, object]


def detect_conflicts(candidates: CandidateLookupResult) -> IdentityConflictReport:
    """Inspect all identifier hits to detect cross-customer collisions or ambiguity."""
    ext_ids = {h.customer_id for h in candidates.external_id_hits}
    ver_email_ids = {h.customer_id for h in candidates.verified_email_hits}
    unver_email_ids = {h.customer_id for h in candidates.unverified_email_hits}
    ver_phone_ids = {h.customer_id for h in candidates.verified_phone_hits}
    unver_phone_ids = {h.customer_id for h in candidates.unverified_phone_hits}

    all_strong = ext_ids | ver_email_ids | ver_phone_ids
    all_ident_candidates = all_strong | unver_email_ids | unver_phone_ids

    # Case 1: Multiple distinct customers match via strong (P1/P2/P3) rules.
    if len(all_strong) > 1:
        conflict_type = "external_id_conflict" if ext_ids else "multi_candidate"
        return IdentityConflictReport(
            has_conflict=True,
            conflict_type=conflict_type,
            priority="critical" if ext_ids else "high",
            candidate_customer_ids=tuple(sorted(all_strong, key=str)),
            details={
                "external_id_customer_ids": sorted(str(x) for x in ext_ids),
                "verified_email_customer_ids": sorted(str(x) for x in ver_email_ids),
                "verified_phone_customer_ids": sorted(str(x) for x in ver_phone_ids),
                "unverified_email_customer_ids": sorted(str(x) for x in unver_email_ids),
                "unverified_phone_customer_ids": sorted(str(x) for x in unver_phone_ids),
                "reason": "Strong identifiers resolve to multiple distinct customers.",
            },
        )

    # Case 2: One strong match exists, but an unverified identifier points to a DIFFERENT customer.
    if len(all_strong) == 1 and len(all_ident_candidates) > 1:
        return IdentityConflictReport(
            has_conflict=True,
            conflict_type="identifier_conflict",
            priority="high",
            candidate_customer_ids=tuple(sorted(all_ident_candidates, key=str)),
            details={
                "strong_customer_ids": sorted(str(x) for x in all_strong),
                "external_id_customer_ids": sorted(str(x) for x in ext_ids),
                "unverified_email_customer_ids": sorted(str(x) for x in unver_email_ids),
                "unverified_phone_customer_ids": sorted(str(x) for x in unver_phone_ids),
                "reason": (
                    "Incoming record matches one customer strongly but shares an email or phone "
                    "with a different customer."
                ),
            },
        )

    # Case 3: No strong match, multiple unverified contact candidates.
    if not all_strong and len(all_ident_candidates) > 1:
        return IdentityConflictReport(
            has_conflict=True,
            conflict_type="multi_candidate",
            priority="high",
            candidate_customer_ids=tuple(sorted(all_ident_candidates, key=str)),
            details={
                "unverified_email_customer_ids": sorted(str(x) for x in unver_email_ids),
                "unverified_phone_customer_ids": sorted(str(x) for x in unver_phone_ids),
                "reason": "Unverified contact identifiers match multiple existing customers.",
            },
        )

    return IdentityConflictReport(
        has_conflict=False,
        conflict_type=None,
        priority="low",
        candidate_customer_ids=tuple(sorted(all_ident_candidates, key=str)),
        details={},
    )
