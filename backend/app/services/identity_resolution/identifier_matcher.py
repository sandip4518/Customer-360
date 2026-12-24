"""Tenant-scoped deterministic SQL identifier and candidate lookups."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerIdentifier


@dataclass(frozen=True, slots=True)
class IdentifierMatchHit:
    """Customer resolved by an identifier lookup (with merged-root traversal provenance)."""

    customer_id: uuid.UUID  # Active surviving root customer UUID
    original_customer_id: uuid.UUID  # Customer ID directly linked to the identifier
    identifier_id: uuid.UUID
    identifier_type: str
    normalized_value: str
    is_verified: bool
    traversed_merge: bool


@dataclass(frozen=True, slots=True)
class CandidateLookupResult:
    """All deterministic and review-triggering candidate hits within a single organization."""

    external_id_hits: tuple[IdentifierMatchHit, ...]
    verified_email_hits: tuple[IdentifierMatchHit, ...]
    unverified_email_hits: tuple[IdentifierMatchHit, ...]
    verified_phone_hits: tuple[IdentifierMatchHit, ...]
    unverified_phone_hits: tuple[IdentifierMatchHit, ...]
    name_only_customer_ids: tuple[uuid.UUID, ...]


def resolve_surviving_customer_id(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    max_depth: int = 10,
) -> tuple[uuid.UUID, bool]:
    """Follow merged_into_customer_id links safely to find the active root customer."""
    current_id = customer_id
    visited: set[uuid.UUID] = set()
    traversed = False
    for _ in range(max_depth):
        if current_id in visited:
            break
        visited.add(current_id)
        row = session.execute(
            select(Customer.lifecycle_status, Customer.merged_into_customer_id).where(
                Customer.id == current_id,
                Customer.organization_id == organization_id,
            )
        ).first()
        if row is None:
            break
        status_val, merged_into = row
        if status_val == "merged" and merged_into is not None:
            current_id = merged_into
            traversed = True
        else:
            break
    return current_id, traversed


def _map_hits(
    session: Session,
    *,
    organization_id: uuid.UUID,
    rows: list[tuple[uuid.UUID, uuid.UUID, str, str, bool]],
) -> tuple[IdentifierMatchHit, ...]:
    hits: list[IdentifierMatchHit] = []
    seen_roots: set[uuid.UUID] = set()
    for ident_id, cust_id, ident_type, norm_val, is_ver in rows:
        root_id, traversed = resolve_surviving_customer_id(
            session, organization_id=organization_id, customer_id=cust_id
        )
        # Keep distinct root customer hits (keep first identifier row per root).
        if root_id in seen_roots:
            continue
        seen_roots.add(root_id)
        hits.append(
            IdentifierMatchHit(
                customer_id=root_id,
                original_customer_id=cust_id,
                identifier_id=ident_id,
                identifier_type=ident_type,
                normalized_value=norm_val,
                is_verified=is_ver,
                traversed_merge=traversed,
            )
        )
    return tuple(hits)


def lookup_candidates(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID | None,
    external_id_norm: str | None,
    email_norm: str | None,
    email_is_verified: bool,
    phone_norm: str | None,
    phone_is_verified: bool,
    phone_is_unambiguous: bool,
    name_norm: str | None,
    exclude_customer_id: uuid.UUID | None = None,
) -> CandidateLookupResult:
    """Execute indexed tenant-scoped lookups for P1/P2/P3 and review-only candidates."""
    ext_hits: tuple[IdentifierMatchHit, ...] = ()
    ver_email_hits: tuple[IdentifierMatchHit, ...] = ()
    unver_email_hits: tuple[IdentifierMatchHit, ...] = ()
    ver_phone_hits: tuple[IdentifierMatchHit, ...] = ()
    unver_phone_hits: tuple[IdentifierMatchHit, ...] = ()
    name_ids: tuple[uuid.UUID, ...] = ()

    # Single combined roundtrip across external_id, email, and phone in customer_identifiers.
    predicates = []
    if external_id_norm and source_system_id is not None:
        predicates.append(
            and_(
                CustomerIdentifier.source_system_id == source_system_id,
                CustomerIdentifier.identifier_type == "external_id",
                CustomerIdentifier.normalized_value == external_id_norm,
            )
        )
    if email_norm:
        predicates.append(
            and_(
                CustomerIdentifier.identifier_type == "email",
                CustomerIdentifier.normalized_value == email_norm,
            )
        )
    if phone_norm:
        predicates.append(
            and_(
                CustomerIdentifier.identifier_type == "phone",
                CustomerIdentifier.normalized_value == phone_norm,
            )
        )

    raw_ext: list[tuple[uuid.UUID, uuid.UUID, str, str, bool]] = []
    email_rows: list[tuple[uuid.UUID, uuid.UUID, str, str, bool]] = []
    phone_rows: list[tuple[uuid.UUID, uuid.UUID, str, str, bool]] = []

    if predicates:
        all_rows = session.execute(
            select(
                CustomerIdentifier.id,
                CustomerIdentifier.customer_id,
                CustomerIdentifier.identifier_type,
                CustomerIdentifier.normalized_value,
                CustomerIdentifier.is_verified,
            ).where(
                CustomerIdentifier.organization_id == organization_id,
                or_(*predicates),
            )
        ).all()
        for r in all_rows:
            tup = (r[0], r[1], r[2], r[3], bool(r[4]))
            if tup[2] == "external_id":
                raw_ext.append(tup)
            elif tup[2] == "email":
                email_rows.append(tup)
            elif tup[2] == "phone":
                phone_rows.append(tup)

    # Priority 1: Exact external_id within (org_id, source_system_id).
    if raw_ext:
        ext_hits = _map_hits(session, organization_id=organization_id, rows=raw_ext)

    # Priority 2: Email (split verified vs unverified; never mix!).
    if email_norm:
        if email_rows:
            if email_is_verified:
                ver_rows = [r for r in email_rows if r[4]]
                unver_rows = [r for r in email_rows if not r[4]]
                ver_email_hits = _map_hits(session, organization_id=organization_id, rows=ver_rows)
                unver_email_hits = _map_hits(
                    session, organization_id=organization_id, rows=unver_rows
                )
            else:
                unver_email_hits = _map_hits(
                    session, organization_id=organization_id, rows=email_rows
                )
        else:
            # Fallback check on canonical customers.primary_email when no identifier row exists.
            prim_rows = list(
                session.execute(
                    select(Customer.id).where(
                        Customer.organization_id == organization_id,
                        Customer.primary_email == email_norm,
                        Customer.lifecycle_status != "anonymized",
                    )
                )
                .scalars()
                .all()
            )
            if prim_rows:
                synth = [(uuid.UUID(int=0), cid, "email", email_norm, False) for cid in prim_rows]
                unver_email_hits = _map_hits(session, organization_id=organization_id, rows=synth)

    # Priority 3: Phone (strictly unambiguous E.164 AND verified on both sides for auto-match).
    if phone_rows:
        if phone_is_verified and phone_is_unambiguous:
            ver_p = [r for r in phone_rows if r[4]]
            unver_p = [r for r in phone_rows if not r[4]]
            ver_phone_hits = _map_hits(session, organization_id=organization_id, rows=ver_p)
            unver_phone_hits = _map_hits(session, organization_id=organization_id, rows=unver_p)
        else:
            unver_phone_hits = _map_hits(session, organization_id=organization_id, rows=phone_rows)

    # Name-only candidates (NEVER auto-matched or auto-merged; strictly triggers manual review).
    if (
        name_norm
        and not ext_hits
        and not ver_email_hits
        and not unver_email_hits
        and not ver_phone_hits
        and not unver_phone_hits
    ):
        stmt = select(Customer.id).where(
            Customer.organization_id == organization_id,
            func.lower(Customer.full_name) == name_norm,
            Customer.lifecycle_status.in_(("active", "inactive")),
        )
        if exclude_customer_id is not None:
            stmt = stmt.where(Customer.id != exclude_customer_id)
        name_ids = tuple(session.execute(stmt.limit(10)).scalars().all())

    if exclude_customer_id is not None:
        ext_hits = tuple(h for h in ext_hits if h.customer_id != exclude_customer_id)
        ver_email_hits = tuple(h for h in ver_email_hits if h.customer_id != exclude_customer_id)
        unver_email_hits = tuple(
            h for h in unver_email_hits if h.customer_id != exclude_customer_id
        )
        ver_phone_hits = tuple(h for h in ver_phone_hits if h.customer_id != exclude_customer_id)
        unver_phone_hits = tuple(
            h for h in unver_phone_hits if h.customer_id != exclude_customer_id
        )

    return CandidateLookupResult(
        external_id_hits=ext_hits,
        verified_email_hits=ver_email_hits,
        unverified_email_hits=unver_email_hits,
        verified_phone_hits=ver_phone_hits,
        unverified_phone_hits=unver_phone_hits,
        name_only_customer_ids=name_ids,
    )
