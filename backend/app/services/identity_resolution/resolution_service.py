"""Identity resolution persistence orchestration (safe create, non-destructive enrich, review)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerIdentifier, IdentityMatchReview
from app.services.identity_resolution.identifier_matcher import lookup_candidates
from app.services.identity_resolution.match_evaluator import (
    ResolutionDecision,
    ResolutionOutcome,
    evaluate_match,
)
from app.services.identity_resolution.normalizers import (
    IncomingCustomerData,
    NormalizedIdentifier,
    derive_display_name,
    normalize_customer_email,
    normalize_customer_phone,
    normalize_external_id,
    normalize_name_for_comparison,
)


@dataclass(frozen=True, slots=True)
class ResolutionExecutionResult:
    """Result returned to ingestion or direct callers after applying a resolution decision."""

    decision: ResolutionDecision
    customer_id: uuid.UUID | None = None
    review_id: uuid.UUID | None = None
    error_code: str | None = None
    error_message: str | None = None


def _parse_first_seen(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(tz=UTC)
    candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(candidate)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        return datetime.now(tz=UTC)


def _attach_identifier_if_missing(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    source_system_id: uuid.UUID | None,
    ingestion_record_id: uuid.UUID | None,
    ident: NormalizedIdentifier,
    match_method: str,
    match_confidence: Decimal,
) -> None:
    """Persist identifier provenance without duplicating identical mappings on the same customer."""
    stmt = select(CustomerIdentifier).where(
        CustomerIdentifier.organization_id == organization_id,
        CustomerIdentifier.customer_id == customer_id,
        CustomerIdentifier.identifier_type == ident.identifier_type,
        CustomerIdentifier.normalized_value == ident.normalized_value,
    )
    if ident.identifier_type == "external_id":
        stmt = stmt.where(CustomerIdentifier.source_system_id == source_system_id)
    existing = session.execute(stmt.limit(1)).scalar_one_or_none()
    now = datetime.now(tz=UTC)
    if existing is not None:
        # Upgrade verification state only when explicitly newly verified; never downgrade.
        if ident.is_verified and not existing.is_verified:
            existing.is_verified = True
            existing.verification_provenance = ident.verification_provenance
            existing.verified_at = now
        return

    session.add(
        CustomerIdentifier(
            organization_id=organization_id,
            customer_id=customer_id,
            source_system_id=source_system_id,
            ingestion_record_id=ingestion_record_id,
            identifier_type=ident.identifier_type,
            raw_value=ident.raw_value[:255],
            normalized_value=ident.normalized_value[:255],
            is_verified=ident.is_verified,
            verification_provenance=ident.verification_provenance,
            verified_at=now if ident.is_verified else None,
            match_method=match_method,
            match_confidence=match_confidence,
        )
    )


def _build_identifiers_from_incoming(
    data: IncomingCustomerData,
) -> tuple[
    NormalizedIdentifier | None,
    NormalizedIdentifier | None,
    NormalizedIdentifier | None,
    list[NormalizedIdentifier],
]:
    ext = normalize_external_id(data.external_id)
    email = normalize_customer_email(
        data.email,
        is_verified=data.email_verified,
        verification_provenance=data.email_verification_provenance,
    )
    phone = normalize_customer_phone(
        data.phone,
        country_code=data.country_code,
        is_verified=data.phone_verified,
        verification_provenance=data.phone_verification_provenance,
    )
    all_idents = [i for i in (ext, email, phone) if i is not None]
    return ext, email, phone, all_idents


def resolve_customer_record(
    session: Session,
    *,
    organization_id: uuid.UUID,
    data: IncomingCustomerData,
    source_system_id: uuid.UUID | None = None,
    ingestion_record_id: uuid.UUID | None = None,
    check_existing_review: bool = True,
) -> ResolutionExecutionResult:
    """Resolve one validated customer record strictly within the active organization.

    - Never auto-merges two existing customers.
    - Never auto-matches on unverified email/phone, ambiguous phone, or name alone.
    - Fills only NULL canonical fields on matched customers (never silently overwrites).
    - Idempotent on retries (skips duplicate pending reviews for the same ingestion record).
    """
    try:
        ext_ident, email_ident, phone_ident, all_idents = _build_identifiers_from_incoming(data)
    except ValueError as exc:
        return ResolutionExecutionResult(
            decision=ResolutionDecision(
                outcome=ResolutionOutcome.REJECTED_INVALID_RECORD,
                reasons={"rule": "normalization_failed", "summary": str(exc)},
            ),
            error_code="INVALID_IDENTIFIER",
            error_message=str(exc),
        )

    display_name = derive_display_name(data.full_name, data.first_name, data.last_name)
    name_norm = normalize_name_for_comparison(display_name)
    if not all_idents and not display_name:
        return ResolutionExecutionResult(
            decision=ResolutionDecision(
                outcome=ResolutionOutcome.REJECTED_INVALID_RECORD,
                reasons={
                    "rule": "insufficient_attributes",
                    "summary": "Customer record has neither identifiers nor a name.",
                },
            ),
            error_code="INSUFFICIENT_IDENTITY_DATA",
            error_message="Customer record must contain at least one identifier or name.",
        )

    # Check if an existing pending review already covers this ingestion record (retry safety).
    if check_existing_review and ingestion_record_id is not None:
        existing_review = session.execute(
            select(IdentityMatchReview).where(
                IdentityMatchReview.organization_id == organization_id,
                IdentityMatchReview.ingestion_record_id == ingestion_record_id,
                IdentityMatchReview.status == "pending",
            )
        ).scalar_one_or_none()
        if existing_review is not None:
            return ResolutionExecutionResult(
                decision=ResolutionDecision(
                    outcome=ResolutionOutcome.REVIEW_REQUIRED,
                    match_priority=4,
                    confidence_score=existing_review.confidence_score,
                    review_type=existing_review.review_type,
                    review_priority=existing_review.priority,
                    primary_candidate_id=existing_review.primary_customer_id,
                    secondary_candidate_id=existing_review.candidate_customer_id,
                    reasons=dict(existing_review.match_reasons_json),
                    conflict_details=dict(existing_review.conflict_details_json),
                ),
                review_id=existing_review.id,
            )

    candidates = lookup_candidates(
        session,
        organization_id=organization_id,
        source_system_id=source_system_id,
        external_id_norm=ext_ident.normalized_value if ext_ident else None,
        email_norm=email_ident.normalized_value if email_ident else None,
        email_is_verified=bool(email_ident and email_ident.is_verified),
        phone_norm=phone_ident.normalized_value if phone_ident else None,
        phone_is_verified=bool(phone_ident and phone_ident.is_verified),
        phone_is_unambiguous=bool(phone_ident and phone_ident.is_unambiguous),
        name_norm=name_norm,
    )
    decision = evaluate_match(candidates)

    if decision.outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED:
        cc = data.country_code.strip().upper()[:2] if data.country_code else None
        new_cid = uuid.uuid4()
        now = datetime.now(tz=UTC)
        customer = Customer(
            id=new_cid,
            organization_id=organization_id,
            full_name=display_name,
            first_name=data.first_name.strip()[:100] if data.first_name else None,
            last_name=data.last_name.strip()[:100] if data.last_name else None,
            primary_email=email_ident.normalized_value if email_ident else None,
            primary_phone=phone_ident.normalized_value if phone_ident else None,
            country_code=cc,
            city=data.city.strip()[:100] if data.city else None,
            lifecycle_status="active",
            first_seen_at=_parse_first_seen(data.first_seen_at),
            metadata_json={"initial_source_system_id": str(source_system_id)}
            if source_system_id
            else {},
        )
        session.add(customer)
        # Brand-new customer UUID has zero prior identifiers: insert directly in one flush.
        for ident in all_idents:
            session.add(
                CustomerIdentifier(
                    organization_id=organization_id,
                    customer_id=new_cid,
                    source_system_id=source_system_id,
                    ingestion_record_id=ingestion_record_id,
                    identifier_type=ident.identifier_type,
                    raw_value=ident.raw_value[:255],
                    normalized_value=ident.normalized_value[:255],
                    is_verified=ident.is_verified,
                    verification_provenance=ident.verification_provenance,
                    verified_at=now if ident.is_verified else None,
                    match_method="initial_create",
                    match_confidence=Decimal("1.0000"),
                )
            )
        session.flush()
        return ResolutionExecutionResult(decision=decision, customer_id=new_cid)

    if (
        decision.outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER
        and decision.matched_customer_id
    ):
        customer = session.execute(
            select(Customer)
            .where(
                Customer.id == decision.matched_customer_id,
                Customer.organization_id == organization_id,
            )
            .with_for_update()
        ).scalar_one()

        # Non-destructive enrichment: fill ONLY missing (NULL) canonical attributes.
        if customer.full_name is None and display_name is not None:
            customer.full_name = display_name
        if customer.first_name is None and data.first_name:
            customer.first_name = data.first_name.strip()[:100]
        if customer.last_name is None and data.last_name:
            customer.last_name = data.last_name.strip()[:100]
        if customer.primary_email is None and email_ident is not None:
            customer.primary_email = email_ident.normalized_value
        if customer.primary_phone is None and phone_ident is not None:
            customer.primary_phone = phone_ident.normalized_value
        if customer.country_code is None and data.country_code:
            customer.country_code = data.country_code.strip().upper()[:2]
        if customer.city is None and data.city:
            customer.city = data.city.strip()[:100]

        for ident in all_idents:
            _attach_identifier_if_missing(
                session,
                organization_id=organization_id,
                customer_id=customer.id,
                source_system_id=source_system_id,
                ingestion_record_id=ingestion_record_id,
                ident=ident,
                match_method=decision.match_method or "exact_external_id",
                match_confidence=decision.confidence_score,
            )
        session.flush()
        return ResolutionExecutionResult(decision=decision, customer_id=customer.id)

    # REVIEW_REQUIRED: persist an explainable manual review case (never auto-merge).
    assert decision.primary_candidate_id is not None
    incoming_snapshot: dict[str, object] = {
        "external_id": ext_ident.normalized_value if ext_ident else None,
        "full_name": display_name,
        "first_name": data.first_name,
        "last_name": data.last_name,
        "email": email_ident.normalized_value if email_ident else None,
        "email_verified": bool(email_ident and email_ident.is_verified),
        "phone": phone_ident.normalized_value if phone_ident else None,
        "phone_verified": bool(phone_ident and phone_ident.is_verified),
        "phone_unambiguous": bool(phone_ident and phone_ident.is_unambiguous),
        "country_code": data.country_code.strip().upper()[:2] if data.country_code else None,
        "city": data.city,
        "first_seen_at": data.first_seen_at,
    }
    conflict_payload = dict(decision.conflict_details)
    conflict_payload["incoming_snapshot"] = incoming_snapshot

    review = IdentityMatchReview(
        organization_id=organization_id,
        primary_customer_id=decision.primary_candidate_id,
        candidate_customer_id=decision.secondary_candidate_id,
        candidate_customer_ids_json=[str(cid) for cid in decision.all_candidate_ids],
        source_system_id=source_system_id,
        ingestion_record_id=ingestion_record_id,
        review_type=decision.review_type or "potential_duplicate",
        priority=decision.review_priority,
        confidence_score=decision.confidence_score,
        match_reasons_json=dict(decision.reasons),
        conflict_details_json=conflict_payload,
        status="pending",
    )
    try:
        with session.begin_nested():
            session.add(review)
            session.flush()
    except IntegrityError:
        existing = session.execute(
            select(IdentityMatchReview).where(
                IdentityMatchReview.organization_id == organization_id,
                IdentityMatchReview.ingestion_record_id == ingestion_record_id,
                IdentityMatchReview.status == "pending",
            )
        ).scalar_one()
        return ResolutionExecutionResult(decision=decision, review_id=existing.id)

    return ResolutionExecutionResult(decision=decision, review_id=review.id)


def attach_incoming_snapshot_to_customer(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    source_system_id: uuid.UUID | None,
    ingestion_record_id: uuid.UUID | None,
    incoming_snapshot: dict[str, object],
    match_method: str,
) -> Customer:
    """Apply an approved manual review linking an unmaterialized ingestion record to a customer."""
    customer = session.execute(
        select(Customer)
        .where(Customer.id == customer_id, Customer.organization_id == organization_id)
        .with_for_update()
    ).scalar_one()

    data = IncomingCustomerData(
        external_id=_opt_str(incoming_snapshot.get("external_id")),
        full_name=_opt_str(incoming_snapshot.get("full_name")),
        first_name=_opt_str(incoming_snapshot.get("first_name")),
        last_name=_opt_str(incoming_snapshot.get("last_name")),
        email=_opt_str(incoming_snapshot.get("email")),
        email_verified=bool(incoming_snapshot.get("email_verified", False)),
        phone=_opt_str(incoming_snapshot.get("phone")),
        phone_verified=bool(incoming_snapshot.get("phone_verified", False)),
        country_code=_opt_str(incoming_snapshot.get("country_code")),
        city=_opt_str(incoming_snapshot.get("city")),
        first_seen_at=_opt_str(incoming_snapshot.get("first_seen_at")),
    )
    _, email_ident, phone_ident, all_idents = _build_identifiers_from_incoming(data)

    if customer.full_name is None and data.full_name:
        customer.full_name = data.full_name[:200]
    if customer.primary_email is None and email_ident is not None:
        customer.primary_email = email_ident.normalized_value
    if customer.primary_phone is None and phone_ident is not None:
        customer.primary_phone = phone_ident.normalized_value
    if customer.country_code is None and data.country_code:
        customer.country_code = data.country_code[:2]
    if customer.city is None and data.city:
        customer.city = data.city[:100]

    for ident in all_idents:
        _attach_identifier_if_missing(
            session,
            organization_id=organization_id,
            customer_id=customer.id,
            source_system_id=source_system_id,
            ingestion_record_id=ingestion_record_id,
            ident=ident,
            match_method=match_method,
            match_confidence=Decimal("1.0000"),
        )
    session.flush()
    return customer


def create_distinct_customer_from_snapshot(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID | None,
    ingestion_record_id: uuid.UUID | None,
    incoming_snapshot: dict[str, object],
) -> Customer:
    """Create a brand-new distinct customer when a reviewer rejects a proposed match."""
    data = IncomingCustomerData(
        external_id=_opt_str(incoming_snapshot.get("external_id")),
        full_name=_opt_str(incoming_snapshot.get("full_name")),
        first_name=_opt_str(incoming_snapshot.get("first_name")),
        last_name=_opt_str(incoming_snapshot.get("last_name")),
        email=_opt_str(incoming_snapshot.get("email")),
        email_verified=bool(incoming_snapshot.get("email_verified", False)),
        phone=_opt_str(incoming_snapshot.get("phone")),
        phone_verified=bool(incoming_snapshot.get("phone_verified", False)),
        country_code=_opt_str(incoming_snapshot.get("country_code")),
        city=_opt_str(incoming_snapshot.get("city")),
        first_seen_at=_opt_str(incoming_snapshot.get("first_seen_at")),
    )
    _, email_ident, phone_ident, all_idents = _build_identifiers_from_incoming(data)
    display_name = derive_display_name(data.full_name, data.first_name, data.last_name)

    customer = Customer(
        organization_id=organization_id,
        full_name=display_name,
        first_name=data.first_name[:100] if data.first_name else None,
        last_name=data.last_name[:100] if data.last_name else None,
        primary_email=email_ident.normalized_value if email_ident else None,
        primary_phone=phone_ident.normalized_value if phone_ident else None,
        country_code=data.country_code[:2] if data.country_code else None,
        city=data.city[:100] if data.city else None,
        lifecycle_status="active",
        first_seen_at=_parse_first_seen(data.first_seen_at),
        metadata_json={"created_from_rejected_review": True},
    )
    session.add(customer)
    session.flush()
    for ident in all_idents:
        _attach_identifier_if_missing(
            session,
            organization_id=organization_id,
            customer_id=customer.id,
            source_system_id=source_system_id,
            ingestion_record_id=ingestion_record_id,
            ident=ident,
            match_method="manual_review",
            match_confidence=Decimal("1.0000"),
        )
    session.flush()
    return customer


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None
