"""Auditable, non-destructive, selectively reversible customer merge & unmerge service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.commerce import Order, Transaction
from app.models.customer import Customer, CustomerIdentifier, CustomerMergeHistory
from app.models.ingestion import IngestionRecord
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission

_PROFILE_FIELDS = (
    "full_name",
    "first_name",
    "last_name",
    "primary_email",
    "primary_phone",
    "country_code",
    "city",
)

_ALLOWED_STRATEGIES = frozenset({"verified_priority", "prefer_surviving", "manual_selection"})


def _snapshot_customer_fields(c: Customer) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "full_name": c.full_name,
        "first_name": c.first_name,
        "last_name": c.last_name,
        "primary_email": c.primary_email,
        "primary_phone": c.primary_phone,
        "country_code": c.country_code,
        "city": c.city,
        "lifecycle_status": c.lifecycle_status,
        "merged_into_customer_id": str(c.merged_into_customer_id)
        if c.merged_into_customer_id
        else None,
        "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None,
        "last_activity_at": c.last_activity_at.isoformat() if c.last_activity_at else None,
    }


def _parse_iso_opt(val: Any) -> datetime | None:
    if not val:
        return None
    dt = datetime.fromisoformat(str(val))
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _lock_two_customers(
    session: Session,
    *,
    organization_id: uuid.UUID,
    id_a: uuid.UUID,
    id_b: uuid.UUID,
) -> tuple[Customer, Customer]:
    """Lock two customers in ascending UUID order to guarantee deadlock-free execution."""
    ordered = sorted([id_a, id_b])
    rows = (
        session.execute(
            select(Customer)
            .where(
                Customer.organization_id == organization_id,
                Customer.id.in_(ordered),
            )
            .order_by(Customer.id.asc())
            .with_for_update()
        )
        .scalars()
        .all()
    )
    by_id = {c.id: c for c in rows}
    cust_a = by_id.get(id_a)
    cust_b = by_id.get(id_b)
    if cust_a is None or cust_b is None:
        raise ResourceNotFoundError("One or both customers were not found in this organization.")
    return cust_a, cust_b


def _has_verified_identifier(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    ident_type: str,
    normalized_value: str | None,
) -> bool:
    if not normalized_value:
        return False
    row = session.execute(
        select(CustomerIdentifier.id)
        .where(
            CustomerIdentifier.organization_id == organization_id,
            CustomerIdentifier.customer_id == customer_id,
            CustomerIdentifier.identifier_type == ident_type,
            CustomerIdentifier.normalized_value == normalized_value,
            CustomerIdentifier.is_verified.is_(True),
        )
        .limit(1)
    ).first()
    return row is not None


def _resolve_profile_fields(
    session: Session,
    *,
    organization_id: uuid.UUID,
    surviving: Customer,
    merged: Customer,
    merge_strategy: str,
    field_overrides: dict[str, str | None] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Apply deterministic field-conflict resolution without silently discarding conflicts."""
    decisions: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    overrides = field_overrides or {}

    for field in _PROFILE_FIELDS:
        s_val = getattr(surviving, field)
        m_val = getattr(merged, field)

        if field in overrides and merge_strategy == "manual_selection":
            chosen = overrides[field]
            setattr(surviving, field, chosen)
            decisions[field] = {"rule": "manual_selection", "changed": chosen != s_val}
            if s_val is not None and m_val is not None and s_val != m_val:
                conflicts.append(
                    {"field": field, "resolved_by": "manual_selection", "had_difference": True}
                )
            continue

        if s_val is None and m_val is not None:
            setattr(surviving, field, m_val)
            decisions[field] = {"rule": "filled_from_merged", "changed": True}
            continue

        if s_val is not None and m_val is not None and s_val != m_val:
            if merge_strategy == "verified_priority" and field in (
                "primary_email",
                "primary_phone",
            ):
                ident_type = "email" if field == "primary_email" else "phone"
                s_ver = _has_verified_identifier(
                    session,
                    organization_id=organization_id,
                    customer_id=surviving.id,
                    ident_type=ident_type,
                    normalized_value=s_val,
                )
                m_ver = _has_verified_identifier(
                    session,
                    organization_id=organization_id,
                    customer_id=merged.id,
                    ident_type=ident_type,
                    normalized_value=m_val,
                )
                if m_ver and not s_ver:
                    setattr(surviving, field, m_val)
                    decisions[field] = {"rule": "merged_verified_preferred", "changed": True}
                    conflicts.append(
                        {
                            "field": field,
                            "resolved_by": "verified_priority_merged",
                            "had_difference": True,
                        }
                    )
                    continue

            # Preserve surviving value and explicitly record unresolved conflict.
            decisions[field] = {"rule": "surviving_preserved", "changed": False}
            conflicts.append(
                {
                    "field": field,
                    "resolved_by": "surviving_preserved_conflict",
                    "had_difference": True,
                }
            )
        else:
            decisions[field] = {"rule": "no_change", "changed": False}

    return decisions, conflicts


def merge_customers_in_tx(
    session: Session,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    surviving_customer_id: uuid.UUID,
    merged_customer_id: uuid.UUID,
    reason: str,
    merge_strategy: str = "verified_priority",
    match_method: str = "manual_review",
    review_id: uuid.UUID | None = None,
    field_overrides: dict[str, str | None] | None = None,
) -> CustomerMergeHistory:
    """Execute non-destructive atomic customer merge inside caller's transaction."""
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(message="Merge reason is required.")
    if merge_strategy not in _ALLOWED_STRATEGIES:
        raise ValidationAppError(
            message=f"Unsupported merge_strategy '{merge_strategy}'. "
            f"Allowed: {sorted(_ALLOWED_STRATEGIES)}."
        )
    if surviving_customer_id == merged_customer_id:
        raise ConflictError(
            message="A customer cannot be merged into itself.",
            code="SELF_MERGE",
        )

    surviving, merged = _lock_two_customers(
        session,
        organization_id=organization_id,
        id_a=surviving_customer_id,
        id_b=merged_customer_id,
    )

    if surviving.lifecycle_status == "merged":
        raise ConflictError(
            message="Surviving customer is already merged into another customer.",
            code="ALREADY_MERGED",
        )
    if merged.lifecycle_status == "merged":
        raise ConflictError(
            message="Target customer has already been merged.",
            code="ALREADY_MERGED",
        )
    if surviving.lifecycle_status == "anonymized" or merged.lifecycle_status == "anonymized":
        raise ConflictError(
            message="Anonymized customers cannot participate in a merge.",
            code="INVALID_CUSTOMER_STATE",
        )

    # Capture pre-merge snapshots before modifying anything.
    surviving_before = _snapshot_customer_fields(surviving)
    merged_before = _snapshot_customer_fields(merged)

    # Detect competing external_ids in the same source system (preserved, flagged as conflict).
    surv_ext_sources = {
        r[0]
        for r in session.execute(
            select(CustomerIdentifier.source_system_id).where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.customer_id == surviving.id,
                CustomerIdentifier.identifier_type == "external_id",
                CustomerIdentifier.source_system_id.is_not(None),
            )
        ).all()
    }
    merged_ext_sources = {
        r[0]
        for r in session.execute(
            select(CustomerIdentifier.source_system_id).where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.customer_id == merged.id,
                CustomerIdentifier.identifier_type == "external_id",
                CustomerIdentifier.source_system_id.is_not(None),
            )
        ).all()
    }
    shared_ext_sources = sorted(str(s) for s in (surv_ext_sources & merged_ext_sources))

    # Resolve canonical profile fields deterministically.
    field_decisions, conflicts = _resolve_profile_fields(
        session,
        organization_id=organization_id,
        surviving=surviving,
        merged=merged,
        merge_strategy=merge_strategy,
        field_overrides=field_overrides,
    )
    if shared_ext_sources:
        conflicts.append(
            {
                "field": "external_id",
                "resolved_by": "both_preserved_manual_merge",
                "shared_source_system_ids": shared_ext_sources,
            }
        )

    # Merge temporal boundaries conservatively.
    if merged.first_seen_at and (
        surviving.first_seen_at is None or merged.first_seen_at < surviving.first_seen_at
    ):
        surviving.first_seen_at = merged.first_seen_at
    if merged.last_activity_at and (
        surviving.last_activity_at is None or merged.last_activity_at > surviving.last_activity_at
    ):
        surviving.last_activity_at = merged.last_activity_at

    # Gather exact IDs of related records to reassign for selective safe reversal.
    moved_identifier_ids = list(
        session.execute(
            select(CustomerIdentifier.id).where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.customer_id == merged.id,
            )
        )
        .scalars()
        .all()
    )
    moved_order_ids = list(
        session.execute(
            select(Order.id).where(
                Order.organization_id == organization_id,
                Order.customer_id == merged.id,
            )
        )
        .scalars()
        .all()
    )
    moved_transaction_ids = list(
        session.execute(
            select(Transaction.id).where(
                Transaction.organization_id == organization_id,
                Transaction.customer_id == merged.id,
            )
        )
        .scalars()
        .all()
    )
    moved_ingestion_record_ids = list(
        session.execute(
            select(IngestionRecord.id).where(
                IngestionRecord.organization_id == organization_id,
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == merged.id,
            )
        )
        .scalars()
        .all()
    )

    if moved_identifier_ids:
        session.execute(
            update(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.id.in_(moved_identifier_ids),
            )
            .values(customer_id=surviving.id)
        )
    if moved_order_ids:
        session.execute(
            update(Order)
            .where(
                Order.organization_id == organization_id,
                Order.id.in_(moved_order_ids),
            )
            .values(customer_id=surviving.id)
        )
    if moved_transaction_ids:
        session.execute(
            update(Transaction)
            .where(
                Transaction.organization_id == organization_id,
                Transaction.id.in_(moved_transaction_ids),
            )
            .values(customer_id=surviving.id)
        )
    if moved_ingestion_record_ids:
        session.execute(
            update(IngestionRecord)
            .where(
                IngestionRecord.organization_id == organization_id,
                IngestionRecord.id.in_(moved_ingestion_record_ids),
            )
            .values(resolved_entity_id=surviving.id)
        )

    # Soft-mark merged customer (never delete historical customer row).
    merged.lifecycle_status = "merged"
    merged.merged_into_customer_id = surviving.id
    session.flush()

    surviving_after = _snapshot_customer_fields(surviving)
    history = CustomerMergeHistory(
        organization_id=organization_id,
        surviving_customer_id=surviving.id,
        merged_customer_id=merged.id,
        review_id=review_id,
        match_method=match_method,
        merge_strategy=merge_strategy,
        actor_user_id=actor_user_id,
        reason=clean_reason,
        snapshot_before_json={
            "surviving_before": surviving_before,
            "merged_before": merged_before,
            "moved_identifier_ids": [str(x) for x in moved_identifier_ids],
            "moved_order_ids": [str(x) for x in moved_order_ids],
            "moved_transaction_ids": [str(x) for x in moved_transaction_ids],
            "moved_ingestion_record_ids": [str(x) for x in moved_ingestion_record_ids],
        },
        after_snapshot_json={
            "surviving_after": surviving_after,
            "field_decisions": field_decisions,
            "unresolved_conflicts": conflicts,
        },
    )
    session.add(history)
    session.flush()

    record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="customer.merged",
        resource_type="customer_merge",
        resource_id=history.id,
        metadata={
            "surviving_customer_id": str(surviving.id),
            "merged_customer_id": str(merged.id),
            "merge_strategy": merge_strategy,
            "match_method": match_method,
            "moved_identifiers": len(moved_identifier_ids),
            "moved_orders": len(moved_order_ids),
            "moved_transactions": len(moved_transaction_ids),
            "conflict_count": len(conflicts),
        },
    )
    return history


def merge_customers(
    session: Session,
    *,
    principal: TenantPrincipal,
    surviving_customer_id: uuid.UUID,
    merged_customer_id: uuid.UUID,
    reason: str,
    merge_strategy: str = "verified_priority",
    field_overrides: dict[str, str | None] | None = None,
) -> CustomerMergeHistory:
    require_permission(principal, Permission.CUSTOMERS_MERGE)
    history = merge_customers_in_tx(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        surviving_customer_id=surviving_customer_id,
        merged_customer_id=merged_customer_id,
        reason=reason,
        merge_strategy=merge_strategy,
        match_method="manual_merge",
        field_overrides=field_overrides,
    )
    session.flush()
    session.refresh(history)
    session.commit()
    return history


def reverse_merge(
    session: Session,
    *,
    principal: TenantPrincipal,
    merge_id: uuid.UUID,
    reason: str,
) -> CustomerMergeHistory:
    """Safely and selectively reverse a merge; reject if post-merge edits create ambiguity."""
    require_permission(principal, Permission.CUSTOMERS_MERGE_REVERSE)
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationAppError(message="Reversal reason is required.")

    org_id = principal.organization_id
    history = session.execute(
        select(CustomerMergeHistory)
        .where(
            CustomerMergeHistory.id == merge_id,
            CustomerMergeHistory.organization_id == org_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if history is None:
        raise ResourceNotFoundError("Merge history record not found.")
    if history.is_reversed:
        raise ConflictError(
            message="This merge operation has already been reversed.",
            code="MERGE_ALREADY_REVERSED",
        )

    surviving, merged = _lock_two_customers(
        session,
        organization_id=org_id,
        id_a=history.surviving_customer_id,
        id_b=history.merged_customer_id,
    )

    # Ambiguity check 1: chained merge (surviving itself was later merged into customer C).
    if surviving.lifecycle_status == "merged":
        raise ConflictError(
            message=(
                "Cannot reverse merge because the surviving customer was subsequently merged "
                "into another customer. Reverse the later merge first."
            ),
            code="REVERSAL_AMBIGUOUS",
        )

    # Ambiguity check 2: merged customer no longer points cleanly to this surviving customer.
    if merged.lifecycle_status != "merged" or merged.merged_into_customer_id != surviving.id:
        raise ConflictError(
            message=(
                "Cannot reverse merge because the merged customer state has changed since merge."
            ),
            code="REVERSAL_AMBIGUOUS",
        )

    # Ambiguity check 3: another newer unreversed merge absorbed into surviving after this merge.
    later_merge = session.execute(
        select(CustomerMergeHistory.id)
        .where(
            CustomerMergeHistory.organization_id == org_id,
            CustomerMergeHistory.surviving_customer_id == surviving.id,
            CustomerMergeHistory.is_reversed.is_(False),
            CustomerMergeHistory.created_at > history.created_at,
        )
        .limit(1)
    ).first()
    if later_merge is not None:
        raise ConflictError(
            message=(
                "Cannot reverse merge because a subsequent merge altered the surviving customer. "
                "Reverse newer merges in LIFO order first."
            ),
            code="REVERSAL_AMBIGUOUS",
        )

    snap_before = history.snapshot_before_json or {}
    snap_after = history.after_snapshot_json or {}
    surviving_before = snap_before.get("surviving_before", {})
    merged_before = snap_before.get("merged_before", {})
    surviving_after = snap_after.get("surviving_after", {})

    # Ambiguity check 4: conflicting post-merge manual edit on surviving fields changed by merge.
    for field in _PROFILE_FIELDS:
        before_val = surviving_before.get(field)
        after_val = surviving_after.get(field)
        current_val = getattr(surviving, field)
        if before_val != after_val and current_val != after_val:
            raise ConflictError(
                message=(
                    f"Cannot reverse merge safely because field '{field}' on the surviving "
                    "customer was modified after the merge."
                ),
                code="REVERSAL_AMBIGUOUS",
            )

    # Ambiguity check 5: ensure every originally moved identifier is still on surviving customer.
    moved_ident_ids = [uuid.UUID(x) for x in snap_before.get("moved_identifier_ids", [])]
    if moved_ident_ids:
        owner_rows = session.execute(
            select(CustomerIdentifier.id, CustomerIdentifier.customer_id).where(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.id.in_(moved_ident_ids),
            )
        ).all()
        current_ident_owners: dict[uuid.UUID, uuid.UUID] = {r[0]: r[1] for r in owner_rows}
        for iid in moved_ident_ids:
            owner = current_ident_owners.get(iid)
            if owner != surviving.id:
                raise ConflictError(
                    message=(
                        "Cannot reverse merge safely because an originally moved identifier "
                        "no longer belongs to the surviving customer."
                    ),
                    code="REVERSAL_AMBIGUOUS",
                )

    # Selective reassignment: ONLY exact IDs originally moved from merged -> surviving!
    # Post-merge records created directly on surviving remain untouched.
    moved_order_ids = [uuid.UUID(x) for x in snap_before.get("moved_order_ids", [])]
    moved_tx_ids = [uuid.UUID(x) for x in snap_before.get("moved_transaction_ids", [])]
    moved_ing_ids = [uuid.UUID(x) for x in snap_before.get("moved_ingestion_record_ids", [])]

    if moved_ident_ids:
        session.execute(
            update(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.id.in_(moved_ident_ids),
                CustomerIdentifier.customer_id == surviving.id,
            )
            .values(customer_id=merged.id)
        )
    if moved_order_ids:
        session.execute(
            update(Order)
            .where(
                Order.organization_id == org_id,
                Order.id.in_(moved_order_ids),
                Order.customer_id == surviving.id,
            )
            .values(customer_id=merged.id)
        )
    if moved_tx_ids:
        session.execute(
            update(Transaction)
            .where(
                Transaction.organization_id == org_id,
                Transaction.id.in_(moved_tx_ids),
                Transaction.customer_id == surviving.id,
            )
            .values(customer_id=merged.id)
        )
    if moved_ing_ids:
        session.execute(
            update(IngestionRecord)
            .where(
                IngestionRecord.organization_id == org_id,
                IngestionRecord.id.in_(moved_ing_ids),
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == surviving.id,
            )
            .values(resolved_entity_id=merged.id)
        )

    # Restore merged customer pre-merge state.
    for field in _PROFILE_FIELDS:
        setattr(merged, field, merged_before.get(field))
    merged.lifecycle_status = merged_before.get("lifecycle_status") or "active"
    merged.merged_into_customer_id = None
    if merged_before.get("first_seen_at"):
        merged.first_seen_at = (
            _parse_iso_opt(merged_before["first_seen_at"]) or merged.first_seen_at
        )
    merged.last_activity_at = _parse_iso_opt(merged_before.get("last_activity_at"))

    # Restore surviving customer fields that were changed by the merge.
    for field in _PROFILE_FIELDS:
        if surviving_before.get(field) != surviving_after.get(field):
            setattr(surviving, field, surviving_before.get(field))
    if surviving_before.get("first_seen_at"):
        surviving.first_seen_at = (
            _parse_iso_opt(surviving_before["first_seen_at"]) or surviving.first_seen_at
        )
    surviving.last_activity_at = _parse_iso_opt(surviving_before.get("last_activity_at"))

    history.is_reversed = True
    history.reversed_by_user_id = principal.user_id
    history.reversed_at = datetime.now(tz=UTC)
    history.reversal_reason = clean_reason

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="customer.merge_reversed",
        resource_type="customer_merge",
        resource_id=history.id,
        metadata={
            "surviving_customer_id": str(surviving.id),
            "restored_customer_id": str(merged.id),
            "restored_identifiers": len(moved_ident_ids),
            "restored_orders": len(moved_order_ids),
            "restored_transactions": len(moved_tx_ids),
        },
    )
    session.flush()
    session.refresh(history)
    session.commit()
    return history
