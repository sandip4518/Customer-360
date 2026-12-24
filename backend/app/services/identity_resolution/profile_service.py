"""Unified customer profile, CRUD, provenance history, sources, and tenant-scoped search."""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.commerce import Order, Transaction
from app.models.customer import (
    Customer,
    CustomerIdentifier,
    CustomerMergeHistory,
    IdentityMatchReview,
)
from app.models.ingestion import IngestionRecord, SourceSystem
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.identity_resolution.normalizers import (
    derive_display_name,
    normalize_customer_email,
    normalize_customer_phone,
)

_ALLOWLISTED_SORT_COLUMNS = {
    "created_at": Customer.created_at,
    "updated_at": Customer.updated_at,
    "full_name": Customer.full_name,
    "last_activity_at": Customer.last_activity_at,
}


def _get_customer_or_404(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    for_update: bool = False,
) -> Customer:
    stmt = select(Customer).where(
        Customer.id == customer_id,
        Customer.organization_id == organization_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    customer = session.execute(stmt).scalar_one_or_none()
    if customer is None:
        raise ResourceNotFoundError("Customer not found.")
    return customer


def create_customer(
    session: Session,
    *,
    principal: TenantPrincipal,
    full_name: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    primary_email: str | None = None,
    email_verified: bool = False,
    primary_phone: str | None = None,
    phone_verified: bool = False,
    country_code: str | None = None,
    city: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> Customer:
    """Manually create a unified customer profile with explicit identifier provenance."""
    require_permission(principal, Permission.CUSTOMERS_CREATE)
    org_id = principal.organization_id
    cc = country_code.strip().upper() if country_code else None
    if cc and (len(cc) != 2 or not cc.isalpha()):
        raise ValidationAppError(message="country_code must be a 2-letter ISO code.")

    try:
        email_ident = normalize_customer_email(
            primary_email,
            is_verified=email_verified,
            verification_provenance="manual_admin_verified" if email_verified else None,
        )
        phone_ident = normalize_customer_phone(
            primary_phone,
            country_code=cc,
            is_verified=phone_verified,
            verification_provenance="manual_admin_verified" if phone_verified else None,
        )
    except ValueError as exc:
        raise ValidationAppError(message=str(exc)) from exc

    display_name = derive_display_name(full_name, first_name, last_name)
    if not display_name and email_ident is None and phone_ident is None:
        raise ValidationAppError(
            message="Provide at least a name, email, or phone to create a customer."
        )

    customer = Customer(
        organization_id=org_id,
        full_name=display_name,
        first_name=first_name.strip()[:100] if first_name else None,
        last_name=last_name.strip()[:100] if last_name else None,
        primary_email=email_ident.normalized_value if email_ident else None,
        primary_phone=phone_ident.normalized_value if phone_ident else None,
        country_code=cc,
        city=city.strip()[:100] if city else None,
        lifecycle_status="active",
        metadata_json=metadata_json or {},
    )
    session.add(customer)
    session.flush()

    from datetime import UTC
    from datetime import datetime as _dt

    now = _dt.now(tz=UTC)
    for ident in (email_ident, phone_ident):
        if ident is not None:
            session.add(
                CustomerIdentifier(
                    organization_id=org_id,
                    customer_id=customer.id,
                    source_system_id=None,
                    identifier_type=ident.identifier_type,
                    raw_value=ident.raw_value[:255],
                    normalized_value=ident.normalized_value[:255],
                    is_verified=ident.is_verified,
                    verification_provenance=ident.verification_provenance,
                    verified_at=now if ident.is_verified else None,
                    match_method="manual_entry",
                    match_confidence=Decimal("1.0000"),
                )
            )

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="customer.created",
        resource_type="customer",
        resource_id=customer.id,
        metadata={"has_email": email_ident is not None, "has_phone": phone_ident is not None},
    )
    session.flush()
    session.refresh(customer)
    session.commit()
    return customer


def update_customer(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    updates: dict[str, Any],
) -> Customer:
    require_permission(principal, Permission.CUSTOMERS_UPDATE)
    org_id = principal.organization_id
    customer = _get_customer_or_404(
        session, organization_id=org_id, customer_id=customer_id, for_update=True
    )
    if customer.lifecycle_status in {"merged", "anonymized"}:
        raise ConflictError(
            message=f"Cannot modify a customer in '{customer.lifecycle_status}' state.",
            code="INVALID_CUSTOMER_STATE",
        )

    cc_hint = updates.get("country_code", customer.country_code)
    if "country_code" in updates and updates["country_code"] is not None:
        cc_val = str(updates["country_code"]).strip().upper()
        if len(cc_val) != 2 or not cc_val.isalpha():
            raise ValidationAppError(message="country_code must be a 2-letter ISO code.")
        customer.country_code = cc_val
        cc_hint = cc_val

    try:
        if "primary_email" in updates:
            em = normalize_customer_email(updates["primary_email"])
            customer.primary_email = em.normalized_value if em else None
        if "primary_phone" in updates:
            ph = normalize_customer_phone(updates["primary_phone"], country_code=cc_hint)
            customer.primary_phone = ph.normalized_value if ph else None
    except ValueError as exc:
        raise ValidationAppError(message=str(exc)) from exc

    for key in ("full_name", "first_name", "last_name", "city"):
        if key in updates:
            val = updates[key]
            setattr(customer, key, str(val).strip() if val is not None else None)
    if "lifecycle_status" in updates and updates["lifecycle_status"] is not None:
        new_status = str(updates["lifecycle_status"]).strip().lower()
        if new_status not in {"active", "inactive", "archived"}:
            raise ValidationAppError(
                message=(
                    "lifecycle_status may only be updated to 'active', 'inactive', or 'archived'."
                )
            )
        customer.lifecycle_status = new_status
    if "metadata_json" in updates and updates["metadata_json"] is not None:
        customer.metadata_json = dict(updates["metadata_json"])

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="customer.updated",
        resource_type="customer",
        resource_id=customer.id,
        metadata={"updated_fields": sorted(updates.keys())},
    )
    session.flush()
    session.refresh(customer)
    session.commit()
    return customer


def search_customers(
    session: Session,
    *,
    principal: TenantPrincipal,
    require_search_perm: bool = True,
    q: str | None = None,
    full_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    external_id: str | None = None,
    source_system_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    include_merged: bool = False,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """Parameterized, tenant-scoped, indexed customer search with deterministic pagination."""
    require_permission(
        principal, Permission.CUSTOMERS_SEARCH if require_search_perm else Permission.CUSTOMERS_READ
    )
    if sort_by not in _ALLOWLISTED_SORT_COLUMNS:
        raise ValidationAppError(
            message=f"Unsupported sort_by '{sort_by}'. "
            f"Allowed: {sorted(_ALLOWLISTED_SORT_COLUMNS.keys())}."
        )
    if sort_order not in {"asc", "desc"}:
        raise ValidationAppError(message="sort_order must be 'asc' or 'desc'.")
    if created_from and created_to and created_from > created_to:
        raise ValidationAppError(message="created_from must be <= created_to.")

    org_id = principal.organization_id
    clauses: list[Any] = [Customer.organization_id == org_id]

    if status_filter:
        clauses.append(Customer.lifecycle_status == status_filter.strip().lower())
    elif not include_merged:
        clauses.append(Customer.lifecycle_status != "merged")

    if created_from:
        clauses.append(Customer.created_at >= created_from)
    if created_to:
        clauses.append(Customer.created_at <= created_to)

    if full_name and full_name.strip():
        pattern = f"%{full_name.strip().lower()}%"
        clauses.append(func.lower(Customer.full_name).like(pattern))

    if email and email.strip():
        norm_em = email.strip().lower()
        email_ident_exists = exists().where(
            and_(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == Customer.id,
                CustomerIdentifier.identifier_type == "email",
                CustomerIdentifier.normalized_value == norm_em,
            )
        )
        clauses.append(or_(Customer.primary_email == norm_em, email_ident_exists))

    if phone and phone.strip():
        norm_ph = phone.strip()
        try:
            ph_obj = normalize_customer_phone(norm_ph)
            norm_ph = ph_obj.normalized_value if ph_obj else norm_ph
        except ValueError:
            pass
        phone_ident_exists = exists().where(
            and_(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == Customer.id,
                CustomerIdentifier.identifier_type == "phone",
                CustomerIdentifier.normalized_value == norm_ph,
            )
        )
        clauses.append(or_(Customer.primary_phone == norm_ph, phone_ident_exists))

    if external_id and external_id.strip():
        ext_conds: list[Any] = [
            CustomerIdentifier.organization_id == org_id,
            CustomerIdentifier.customer_id == Customer.id,
            CustomerIdentifier.identifier_type == "external_id",
            CustomerIdentifier.normalized_value == external_id.strip(),
        ]
        if source_system_id is not None:
            ext_conds.append(CustomerIdentifier.source_system_id == source_system_id)
        clauses.append(exists().where(and_(*ext_conds)))
    elif source_system_id is not None:
        clauses.append(
            exists().where(
                and_(
                    CustomerIdentifier.organization_id == org_id,
                    CustomerIdentifier.customer_id == Customer.id,
                    CustomerIdentifier.source_system_id == source_system_id,
                )
            )
        )

    if q and q.strip():
        raw_q = q.strip()
        low_q = f"%{raw_q.lower()}%"
        q_ident = exists().where(
            and_(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == Customer.id,
                CustomerIdentifier.normalized_value == raw_q,
            )
        )
        clauses.append(
            or_(
                func.lower(Customer.full_name).like(low_q),
                Customer.primary_email.like(low_q),
                Customer.primary_phone.like(f"%{raw_q}%"),
                q_ident,
            )
        )

    total = int(session.execute(select(func.count(Customer.id)).where(*clauses)).scalar_one())
    sort_col = _ALLOWLISTED_SORT_COLUMNS[sort_by]
    order_expr = sort_col.asc() if sort_order == "asc" else sort_col.desc()
    stmt: Select[tuple[Customer]] = (
        select(Customer)
        .where(*clauses)
        .order_by(order_expr, Customer.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = list(session.execute(stmt).scalars().all())
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def get_unified_customer_profile(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
) -> dict[str, Any]:
    """Assemble unified profile strictly from existing DB tables (zero fabricated sections)."""
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id
    customer = _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)

    identifiers = list(
        session.execute(
            select(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == customer.id,
            )
            .order_by(CustomerIdentifier.identifier_type.asc(), CustomerIdentifier.created_at.asc())
        )
        .scalars()
        .all()
    )

    source_ids = {i.source_system_id for i in identifiers if i.source_system_id is not None}
    order_src_ids = {
        r[0]
        for r in session.execute(
            select(Order.source_system_id)
            .where(Order.organization_id == org_id, Order.customer_id == customer.id)
            .distinct()
        ).all()
    }
    tx_src_ids = {
        r[0]
        for r in session.execute(
            select(Transaction.source_system_id)
            .where(Transaction.organization_id == org_id, Transaction.customer_id == customer.id)
            .distinct()
        ).all()
    }
    all_src_ids = source_ids | order_src_ids | tx_src_ids
    sources: list[SourceSystem] = []
    if all_src_ids:
        sources = list(
            session.execute(
                select(SourceSystem)
                .where(SourceSystem.organization_id == org_id, SourceSystem.id.in_(all_src_ids))
                .order_by(SourceSystem.name.asc())
            )
            .scalars()
            .all()
        )

    order_count = int(
        session.execute(
            select(func.count(Order.id)).where(
                Order.organization_id == org_id, Order.customer_id == customer.id
            )
        ).scalar_one()
    )
    recent_orders = list(
        session.execute(
            select(Order)
            .where(Order.organization_id == org_id, Order.customer_id == customer.id)
            .order_by(Order.ordered_at.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    tx_count = int(
        session.execute(
            select(func.count(Transaction.id)).where(
                Transaction.organization_id == org_id, Transaction.customer_id == customer.id
            )
        ).scalar_one()
    )
    recent_txs = list(
        session.execute(
            select(Transaction)
            .where(Transaction.organization_id == org_id, Transaction.customer_id == customer.id)
            .order_by(Transaction.occurred_at.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    ingestion_refs = list(
        session.execute(
            select(IngestionRecord)
            .where(
                IngestionRecord.organization_id == org_id,
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == customer.id,
            )
            .order_by(IngestionRecord.created_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    reviews = list(
        session.execute(
            select(IdentityMatchReview)
            .where(
                IdentityMatchReview.organization_id == org_id,
                or_(
                    IdentityMatchReview.primary_customer_id == customer.id,
                    IdentityMatchReview.candidate_customer_id == customer.id,
                ),
            )
            .order_by(IdentityMatchReview.created_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    merges = list(
        session.execute(
            select(CustomerMergeHistory)
            .where(
                CustomerMergeHistory.organization_id == org_id,
                or_(
                    CustomerMergeHistory.surviving_customer_id == customer.id,
                    CustomerMergeHistory.merged_customer_id == customer.id,
                ),
            )
            .order_by(CustomerMergeHistory.created_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )

    verified_count = sum(1 for i in identifiers if i.is_verified)
    unverified_count = len(identifiers) - verified_count
    pending_reviews = sum(1 for r in reviews if r.status == "pending")
    unresolved_conflicts = sum(
        len((m.after_snapshot_json or {}).get("unresolved_conflicts", []))
        for m in merges
        if not m.is_reversed
    )

    return {
        "customer": customer,
        "identifiers": identifiers,
        "sources": sources,
        "orders": {"total_count": order_count, "recent": recent_orders},
        "transactions": {"total_count": tx_count, "recent": recent_txs},
        "ingestion_provenance": ingestion_refs,
        "identity_reviews": reviews,
        "merge_history": merges,
        "data_quality": {
            "total_identifiers": len(identifiers),
            "verified_identifiers": verified_count,
            "unverified_identifiers": unverified_count,
            "pending_review_count": pending_reviews,
            "unresolved_merge_conflicts": unresolved_conflicts,
            "source_count": len(sources),
        },
    }


def list_customer_identifiers(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id
    _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)
    clauses = (
        CustomerIdentifier.organization_id == org_id,
        CustomerIdentifier.customer_id == customer_id,
    )
    total = int(
        session.execute(select(func.count(CustomerIdentifier.id)).where(*clauses)).scalar_one()
    )
    rows = list(
        session.execute(
            select(CustomerIdentifier)
            .where(*clauses)
            .order_by(CustomerIdentifier.identifier_type.asc(), CustomerIdentifier.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def list_customer_sources(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
) -> list[SourceSystem]:
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id
    _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)
    ident_sids = {
        r[0]
        for r in session.execute(
            select(CustomerIdentifier.source_system_id)
            .where(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == customer_id,
                CustomerIdentifier.source_system_id.is_not(None),
            )
            .distinct()
        ).all()
    }
    order_sids = {
        r[0]
        for r in session.execute(
            select(Order.source_system_id)
            .where(Order.organization_id == org_id, Order.customer_id == customer_id)
            .distinct()
        ).all()
    }
    tx_sids = {
        r[0]
        for r in session.execute(
            select(Transaction.source_system_id)
            .where(Transaction.organization_id == org_id, Transaction.customer_id == customer_id)
            .distinct()
        ).all()
    }
    all_sids = ident_sids | order_sids | tx_sids
    if not all_sids:
        return []
    return list(
        session.execute(
            select(SourceSystem)
            .where(SourceSystem.organization_id == org_id, SourceSystem.id.in_(all_sids))
            .order_by(SourceSystem.name.asc())
        )
        .scalars()
        .all()
    )


def list_customer_merge_history(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
) -> list[CustomerMergeHistory]:
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id
    _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)
    return list(
        session.execute(
            select(CustomerMergeHistory)
            .where(
                CustomerMergeHistory.organization_id == org_id,
                or_(
                    CustomerMergeHistory.surviving_customer_id == customer_id,
                    CustomerMergeHistory.merged_customer_id == customer_id,
                ),
            )
            .order_by(CustomerMergeHistory.created_at.desc())
        )
        .scalars()
        .all()
    )


def list_customer_history(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """Chronological provenance & activity history derived strictly from existing tables."""
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id
    _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)

    events: list[dict[str, Any]] = []

    ing_rows = (
        session.execute(
            select(IngestionRecord)
            .where(
                IngestionRecord.organization_id == org_id,
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == customer_id,
            )
            .order_by(IngestionRecord.created_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    for rec in ing_rows:
        events.append(
            {
                "event_type": "ingestion_record",
                "event_id": str(rec.id),
                "occurred_at": rec.created_at,
                "summary": f"Ingested row {rec.row_number} (status: {rec.validation_status})",
                "metadata": {"batch_id": str(rec.batch_id), "row_number": rec.row_number},
            }
        )

    order_rows = (
        session.execute(
            select(Order)
            .where(Order.organization_id == org_id, Order.customer_id == customer_id)
            .order_by(Order.ordered_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    for o in order_rows:
        events.append(
            {
                "event_type": "order",
                "event_id": str(o.id),
                "occurred_at": o.ordered_at,
                "summary": f"Order {o.external_order_id} ({o.order_status})",
                "metadata": {
                    "currency_code": o.currency_code,
                    "total_amount": str(o.total_amount),
                },
            }
        )

    tx_rows = (
        session.execute(
            select(Transaction)
            .where(Transaction.organization_id == org_id, Transaction.customer_id == customer_id)
            .order_by(Transaction.occurred_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    for tx in tx_rows:
        events.append(
            {
                "event_type": "transaction",
                "event_id": str(tx.id),
                "occurred_at": tx.occurred_at,
                "summary": f"{tx.transaction_type.title()} ({tx.status})",
                "metadata": {
                    "currency_code": tx.currency_code,
                    "amount": str(tx.amount),
                },
            }
        )

    review_rows = (
        session.execute(
            select(IdentityMatchReview)
            .where(
                IdentityMatchReview.organization_id == org_id,
                or_(
                    IdentityMatchReview.primary_customer_id == customer_id,
                    IdentityMatchReview.candidate_customer_id == customer_id,
                ),
            )
            .order_by(IdentityMatchReview.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    for rev in review_rows:
        events.append(
            {
                "event_type": "identity_review",
                "event_id": str(rev.id),
                "occurred_at": rev.reviewed_at or rev.created_at,
                "summary": f"Identity review {rev.review_type} ({rev.status})",
                "metadata": {"priority": rev.priority, "status": rev.status},
            }
        )

    merge_rows = (
        session.execute(
            select(CustomerMergeHistory)
            .where(
                CustomerMergeHistory.organization_id == org_id,
                or_(
                    CustomerMergeHistory.surviving_customer_id == customer_id,
                    CustomerMergeHistory.merged_customer_id == customer_id,
                ),
            )
            .order_by(CustomerMergeHistory.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    for mh in merge_rows:
        events.append(
            {
                "event_type": "customer_merge",
                "event_id": str(mh.id),
                "occurred_at": mh.created_at,
                "summary": f"Merged ({mh.merge_strategy})"
                + (" [reversed]" if mh.is_reversed else ""),
                "metadata": {
                    "surviving_customer_id": str(mh.surviving_customer_id),
                    "merged_customer_id": str(mh.merged_customer_id),
                    "is_reversed": mh.is_reversed,
                },
            }
        )

    events.sort(key=lambda e: e["occurred_at"], reverse=True)
    total = len(events)
    start = (page - 1) * page_size
    return {
        "items": events[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }
