"""Tenant-scoped customer PII export and structured anonymization service (FR-049).

Reuses ``Permission.ORG_UPDATE`` (held strictly by OWNER and ADMIN) with zero schema changes.
Structured PII is scrubbed in place on ``customers`` and ``customer_identifiers`` while preserving
referential integrity, financial/analytics aggregates, and append-only audit/event tables.
Free-text records, staging payloads, and merge snapshots are explicitly counted and disclosed in
the response rather than silently claimed to be erased.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.core.permissions import Permission
from app.models.campaigns import CampaignAudienceMember, CampaignEvent
from app.models.commerce import Order, OrderItem, Transaction
from app.models.customer import (
    Customer,
    CustomerIdentifier,
    CustomerMergeHistory,
    IdentityMatchReview,
)
from app.models.experience import CustomerFeedback, Followup, Interaction
from app.models.ingestion import IngestionRecord
from app.models.ml import CustomerPrediction, CustomerSegment, CustomerSegmentMember
from app.models.support_tickets import SupportTicket, SupportTicketEvent
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.identity_resolution.profile_service import _get_customer_or_404

_EXPORT_SCHEMA_VERSION = "1.0.0"

_EXPORT_DISCLOSURES: list[str] = [
    "This export contains personal and operational data for a single customer within the active "
    "organization. Store and transmit it securely.",
    "Only database records linked to this exact customer_id are included. If this customer was "
    "merged into or received records from another profile, review merge_history entries.",
]

_ANONYMIZE_NOTICES: list[str] = [
    "Structured PII on the customer profile and all linked customer_identifiers has been replaced "
    "with a deterministic non-PII token.",
    "Historical orders, transactions, segment memberships, ML predictions, and append-only event "
    "logs (support_ticket_events, campaign_events) are preserved for financial, analytical, and "
    "audit integrity.",
    "Free-text fields in interactions, followups, customer_feedback, and support_tickets, plus "
    "raw ingestion_records staging payloads and customer_merge_history snapshots, are NOT "
    "automatically rewritten and require manual review if they contain personal data.",
]


def _json_safe(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _row_dict(obj: Any, columns: tuple[str, ...]) -> dict[str, Any]:
    return {col: _json_safe(getattr(obj, col)) for col in columns}


def _anonymization_token(organization_id: uuid.UUID, customer_id: uuid.UUID) -> str:
    digest = hashlib.sha256(f"c360-anon:{organization_id}:{customer_id}".encode()).hexdigest()
    return f"anon-{digest[:16]}"


def scrub_customer_structured_pii(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer: Customer,
    now: datetime,
) -> tuple[str, int]:
    """Scrub structured PII on ``customer`` and linked ``customer_identifiers`` in place."""
    token = _anonymization_token(organization_id, customer.id)

    customer.full_name = f"Anonymized Customer ({token})"
    customer.first_name = None
    customer.last_name = None
    customer.primary_email = None
    customer.primary_phone = None
    customer.country_code = None
    customer.city = None
    customer.lifecycle_status = "anonymized"
    customer.metadata_json = {
        "anonymized": True,
        "anonymized_at": now.isoformat(),
        "anonymization_token": token,
    }

    identifiers = (
        session.execute(
            select(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.customer_id == customer.id,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for ident in identifiers:
        short_ident = str(ident.id).replace("-", "")[:8]
        ident.raw_value = f"[ANONYMIZED:{token}:{short_ident}]"
        ident.normalized_value = f"{token}:{short_ident}"
        ident.is_verified = False
        ident.verification_provenance = "anonymized"
        ident.verified_at = None

    return token, len(identifiers)


def export_customer_data(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
) -> dict[str, Any]:
    """Assemble a portable, tenant-scoped PII export across all customer-linked tables."""
    require_permission(principal, Permission.ORG_UPDATE)
    org_id = principal.organization_id
    customer = _get_customer_or_404(session, organization_id=org_id, customer_id=customer_id)

    identifiers = (
        session.execute(
            select(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == org_id,
                CustomerIdentifier.customer_id == customer_id,
            )
            .order_by(CustomerIdentifier.created_at.asc(), CustomerIdentifier.id.asc())
        )
        .scalars()
        .all()
    )

    orders = (
        session.execute(
            select(Order)
            .where(Order.organization_id == org_id, Order.customer_id == customer_id)
            .order_by(Order.ordered_at.asc(), Order.id.asc())
        )
        .scalars()
        .all()
    )
    order_ids = [o.id for o in orders]
    order_items = (
        session.execute(
            select(OrderItem)
            .where(OrderItem.organization_id == org_id, OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.created_at.asc(), OrderItem.id.asc())
        )
        .scalars()
        .all()
        if order_ids
        else []
    )
    transactions = (
        session.execute(
            select(Transaction)
            .where(Transaction.organization_id == org_id, Transaction.customer_id == customer_id)
            .order_by(Transaction.occurred_at.asc(), Transaction.id.asc())
        )
        .scalars()
        .all()
    )
    interactions = (
        session.execute(
            select(Interaction)
            .where(Interaction.organization_id == org_id, Interaction.customer_id == customer_id)
            .order_by(Interaction.occurred_at.asc(), Interaction.id.asc())
        )
        .scalars()
        .all()
    )
    followups = (
        session.execute(
            select(Followup)
            .where(Followup.organization_id == org_id, Followup.customer_id == customer_id)
            .order_by(Followup.due_at.asc(), Followup.id.asc())
        )
        .scalars()
        .all()
    )
    feedback = (
        session.execute(
            select(CustomerFeedback)
            .where(
                CustomerFeedback.organization_id == org_id,
                CustomerFeedback.customer_id == customer_id,
            )
            .order_by(CustomerFeedback.collected_at.asc(), CustomerFeedback.id.asc())
        )
        .scalars()
        .all()
    )
    tickets = (
        session.execute(
            select(SupportTicket)
            .where(
                SupportTicket.organization_id == org_id,
                SupportTicket.customer_id == customer_id,
            )
            .order_by(SupportTicket.opened_at.asc(), SupportTicket.id.asc())
        )
        .scalars()
        .all()
    )
    ticket_ids = [t.id for t in tickets]
    ticket_events = (
        session.execute(
            select(SupportTicketEvent)
            .where(
                SupportTicketEvent.organization_id == org_id,
                SupportTicketEvent.support_ticket_id.in_(ticket_ids),
            )
            .order_by(SupportTicketEvent.created_at.asc(), SupportTicketEvent.id.asc())
        )
        .scalars()
        .all()
        if ticket_ids
        else []
    )
    seg_rows = session.execute(
        select(CustomerSegmentMember, CustomerSegment.segment_key, CustomerSegment.display_name)
        .join(
            CustomerSegment,
            (CustomerSegment.id == CustomerSegmentMember.segment_id)
            & (CustomerSegment.organization_id == CustomerSegmentMember.organization_id),
        )
        .where(
            CustomerSegmentMember.organization_id == org_id,
            CustomerSegmentMember.customer_id == customer_id,
        )
        .order_by(CustomerSegmentMember.assigned_at.asc(), CustomerSegmentMember.id.asc())
    ).all()
    campaign_audiences = (
        session.execute(
            select(CampaignAudienceMember)
            .where(
                CampaignAudienceMember.organization_id == org_id,
                CampaignAudienceMember.customer_id == customer_id,
            )
            .order_by(
                CampaignAudienceMember.snapshotted_at.asc(),
                CampaignAudienceMember.id.asc(),
            )
        )
        .scalars()
        .all()
    )
    campaign_events = (
        session.execute(
            select(CampaignEvent)
            .where(
                CampaignEvent.organization_id == org_id,
                CampaignEvent.customer_id == customer_id,
            )
            .order_by(CampaignEvent.occurred_at.asc(), CampaignEvent.id.asc())
        )
        .scalars()
        .all()
    )
    predictions = (
        session.execute(
            select(CustomerPrediction)
            .where(
                CustomerPrediction.organization_id == org_id,
                CustomerPrediction.customer_id == customer_id,
            )
            .order_by(CustomerPrediction.predicted_at.asc(), CustomerPrediction.id.asc())
        )
        .scalars()
        .all()
    )
    reviews = (
        session.execute(
            select(IdentityMatchReview)
            .where(
                IdentityMatchReview.organization_id == org_id,
                (IdentityMatchReview.primary_customer_id == customer_id)
                | (IdentityMatchReview.candidate_customer_id == customer_id),
            )
            .order_by(IdentityMatchReview.created_at.asc(), IdentityMatchReview.id.asc())
        )
        .scalars()
        .all()
    )
    merge_history = (
        session.execute(
            select(CustomerMergeHistory)
            .where(
                CustomerMergeHistory.organization_id == org_id,
                (CustomerMergeHistory.surviving_customer_id == customer_id)
                | (CustomerMergeHistory.merged_customer_id == customer_id),
            )
            .order_by(CustomerMergeHistory.created_at.asc(), CustomerMergeHistory.id.asc())
        )
        .scalars()
        .all()
    )
    ingestion_refs = (
        session.execute(
            select(IngestionRecord)
            .where(
                IngestionRecord.organization_id == org_id,
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == customer_id,
            )
            .order_by(IngestionRecord.created_at.asc(), IngestionRecord.id.asc())
        )
        .scalars()
        .all()
    )

    exported_at = datetime.now(tz=UTC)
    counts = {
        "identifiers": len(identifiers),
        "orders": len(orders),
        "order_items": len(order_items),
        "transactions": len(transactions),
        "interactions": len(interactions),
        "followups": len(followups),
        "customer_feedback": len(feedback),
        "support_tickets": len(tickets),
        "support_ticket_events": len(ticket_events),
        "segment_memberships": len(seg_rows),
        "campaign_audience_memberships": len(campaign_audiences),
        "campaign_events": len(campaign_events),
        "predictions": len(predictions),
        "identity_reviews": len(reviews),
        "merge_history": len(merge_history),
        "ingestion_records": len(ingestion_refs),
    }

    # Audit strictly records counts (zero PII values).
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="customer.pii_exported",
        resource_type="customer",
        resource_id=customer_id,
        metadata={"export_schema_version": _EXPORT_SCHEMA_VERSION, "record_counts": counts},
    )
    session.commit()

    return {
        "export_schema_version": _EXPORT_SCHEMA_VERSION,
        "exported_at": exported_at,
        "organization_id": org_id,
        "customer_id": customer_id,
        "customer": _row_dict(
            customer,
            (
                "id",
                "organization_id",
                "full_name",
                "first_name",
                "last_name",
                "primary_email",
                "primary_phone",
                "country_code",
                "city",
                "lifecycle_status",
                "merged_into_customer_id",
                "first_seen_at",
                "last_activity_at",
                "metadata_json",
                "created_at",
                "updated_at",
            ),
        ),
        "identifiers": [
            _row_dict(
                row,
                (
                    "id",
                    "source_system_id",
                    "identifier_type",
                    "raw_value",
                    "normalized_value",
                    "is_verified",
                    "verification_provenance",
                    "verified_at",
                    "match_method",
                    "match_confidence",
                    "created_at",
                ),
            )
            for row in identifiers
        ],
        "orders": [
            _row_dict(
                row,
                (
                    "id",
                    "source_system_id",
                    "external_order_id",
                    "order_status",
                    "currency_code",
                    "subtotal_amount",
                    "discount_amount",
                    "tax_amount",
                    "total_amount",
                    "ordered_at",
                    "created_at",
                ),
            )
            for row in orders
        ],
        "order_items": [
            _row_dict(
                row,
                (
                    "id",
                    "order_id",
                    "sku",
                    "product_name",
                    "category",
                    "quantity",
                    "currency_code",
                    "unit_price",
                    "line_total",
                    "created_at",
                ),
            )
            for row in order_items
        ],
        "transactions": [
            _row_dict(
                row,
                (
                    "id",
                    "order_id",
                    "source_system_id",
                    "external_transaction_id",
                    "transaction_type",
                    "status",
                    "currency_code",
                    "amount",
                    "occurred_at",
                    "created_at",
                ),
            )
            for row in transactions
        ],
        "interactions": [
            _row_dict(
                row,
                (
                    "id",
                    "interaction_type",
                    "channel",
                    "subject",
                    "description",
                    "visibility",
                    "direction",
                    "occurred_at",
                    "support_ticket_id",
                    "source_system_id",
                    "source_record_id",
                    "created_at",
                ),
            )
            for row in interactions
        ],
        "followups": [
            _row_dict(
                row,
                (
                    "id",
                    "interaction_id",
                    "title",
                    "description",
                    "due_at",
                    "status",
                    "priority",
                    "completed_at",
                    "created_at",
                ),
            )
            for row in followups
        ],
        "customer_feedback": [
            _row_dict(
                row,
                (
                    "id",
                    "interaction_id",
                    "feedback_type",
                    "rating_scale",
                    "score",
                    "nps_category",
                    "feedback_text",
                    "feedback_source",
                    "collected_at",
                    "created_at",
                ),
            )
            for row in feedback
        ],
        "support_tickets": [
            _row_dict(
                row,
                (
                    "id",
                    "ticket_number",
                    "subject",
                    "description",
                    "category",
                    "priority",
                    "status",
                    "channel",
                    "opened_at",
                    "resolved_at",
                    "closed_at",
                    "resolution_summary",
                    "created_at",
                ),
            )
            for row in tickets
        ],
        "support_ticket_events": [
            _row_dict(
                row,
                (
                    "id",
                    "support_ticket_id",
                    "event_type",
                    "previous_value_json",
                    "new_value_json",
                    "metadata_json",
                    "created_at",
                ),
            )
            for row in ticket_events
        ],
        "segment_memberships": [
            {
                **_row_dict(
                    member,
                    (
                        "id",
                        "segment_id",
                        "snapshot_version",
                        "is_current",
                        "removed_at",
                        "source_type",
                        "assigned_at",
                    ),
                ),
                "segment_key": seg_key,
                "segment_display_name": seg_name,
            }
            for member, seg_key, seg_name in seg_rows
        ],
        "campaign_audience_memberships": [
            _row_dict(
                row,
                (
                    "id",
                    "campaign_id",
                    "source_segment_id",
                    "source_segment_snapshot_version",
                    "audience_snapshot_version",
                    "is_current",
                    "source_type",
                    "snapshotted_at",
                ),
            )
            for row in campaign_audiences
        ],
        "campaign_events": [
            _row_dict(
                row,
                (
                    "id",
                    "campaign_id",
                    "event_type",
                    "occurred_at",
                    "source",
                    "external_event_id",
                    "metadata_json",
                    "created_at",
                ),
            )
            for row in campaign_events
        ],
        "predictions": [
            _row_dict(
                row,
                (
                    "id",
                    "model_id",
                    "model_type",
                    "model_version",
                    "prediction_type",
                    "prediction_value",
                    "prediction_probability",
                    "prediction_horizon_days",
                    "currency_code",
                    "risk_band",
                    "predicted_at",
                ),
            )
            for row in predictions
        ],
        "identity_reviews": [
            _row_dict(
                row,
                (
                    "id",
                    "primary_customer_id",
                    "candidate_customer_id",
                    "review_type",
                    "priority",
                    "confidence_score",
                    "status",
                    "decision_reason",
                    "reviewed_at",
                    "created_at",
                ),
            )
            for row in reviews
        ],
        "merge_history": [
            _row_dict(
                row,
                (
                    "id",
                    "surviving_customer_id",
                    "merged_customer_id",
                    "match_method",
                    "merge_strategy",
                    "reason",
                    "is_reversed",
                    "reversed_at",
                    "reversal_reason",
                    "created_at",
                ),
            )
            for row in merge_history
        ],
        "ingestion_records": [
            _row_dict(
                row,
                (
                    "id",
                    "batch_id",
                    "row_number",
                    "validation_status",
                    "raw_payload",
                    "normalized_payload",
                    "created_at",
                ),
            )
            for row in ingestion_refs
        ],
        "record_counts": counts,
        "disclosures": list(_EXPORT_DISCLOSURES),
    }


def _count_rows(session: Session, stmt: Any) -> int:
    return int(session.execute(stmt).scalar_one() or 0)


def anonymize_customer(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    reason: str,
) -> dict[str, Any]:
    """Scrub structured PII on a canonical customer while preserving referential integrity."""
    require_permission(principal, Permission.ORG_UPDATE)
    org_id = principal.organization_id
    customer: Customer = _get_customer_or_404(
        session, organization_id=org_id, customer_id=customer_id, for_update=True
    )

    if customer.lifecycle_status == "anonymized":
        raise ConflictError(
            message="Customer has already been anonymized.",
            code="ALREADY_ANONYMIZED",
        )
    if customer.lifecycle_status == "merged":
        raise ConflictError(
            message=(
                "Cannot anonymize a merged customer directly; reverse the merge or anonymize "
                "the surviving canonical customer."
            ),
            code="CUSTOMER_MERGED",
        )

    now = datetime.now(tz=UTC)
    token, identifiers_count = scrub_customer_structured_pii(
        session, organization_id=org_id, customer=customer, now=now
    )

    ticket_ids_subq = select(SupportTicket.id).where(
        SupportTicket.organization_id == org_id,
        SupportTicket.customer_id == customer.id,
    )
    preserved_counts = {
        "orders": _count_rows(
            session,
            select(func.count(Order.id)).where(
                Order.organization_id == org_id, Order.customer_id == customer.id
            ),
        ),
        "transactions": _count_rows(
            session,
            select(func.count(Transaction.id)).where(
                Transaction.organization_id == org_id, Transaction.customer_id == customer.id
            ),
        ),
        "segment_memberships": _count_rows(
            session,
            select(func.count(CustomerSegmentMember.id)).where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.customer_id == customer.id,
            ),
        ),
        "predictions": _count_rows(
            session,
            select(func.count(CustomerPrediction.id)).where(
                CustomerPrediction.organization_id == org_id,
                CustomerPrediction.customer_id == customer.id,
            ),
        ),
        "campaign_events": _count_rows(
            session,
            select(func.count(CampaignEvent.id)).where(
                CampaignEvent.organization_id == org_id,
                CampaignEvent.customer_id == customer.id,
            ),
        ),
        "support_ticket_events": _count_rows(
            session,
            select(func.count(SupportTicketEvent.id)).where(
                SupportTicketEvent.organization_id == org_id,
                SupportTicketEvent.support_ticket_id.in_(ticket_ids_subq),
            ),
        ),
    }

    manual_review_counts = {
        "interactions": _count_rows(
            session,
            select(func.count(Interaction.id)).where(
                Interaction.organization_id == org_id, Interaction.customer_id == customer.id
            ),
        ),
        "followups": _count_rows(
            session,
            select(func.count(Followup.id)).where(
                Followup.organization_id == org_id, Followup.customer_id == customer.id
            ),
        ),
        "customer_feedback": _count_rows(
            session,
            select(func.count(CustomerFeedback.id)).where(
                CustomerFeedback.organization_id == org_id,
                CustomerFeedback.customer_id == customer.id,
            ),
        ),
        "support_tickets": _count_rows(
            session,
            select(func.count(SupportTicket.id)).where(
                SupportTicket.organization_id == org_id,
                SupportTicket.customer_id == customer.id,
            ),
        ),
        "ingestion_records": _count_rows(
            session,
            select(func.count(IngestionRecord.id)).where(
                IngestionRecord.organization_id == org_id,
                IngestionRecord.resolved_entity_type == "customer",
                IngestionRecord.resolved_entity_id == customer.id,
            ),
        ),
        "merge_history": _count_rows(
            session,
            select(func.count(CustomerMergeHistory.id)).where(
                CustomerMergeHistory.organization_id == org_id,
                (CustomerMergeHistory.surviving_customer_id == customer.id)
                | (CustomerMergeHistory.merged_customer_id == customer.id),
            ),
        ),
    }

    # Hash the reason so even accidental PII typed into the reason never enters audit_logs.
    reason_cleaned = reason.strip()
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="customer.pii_anonymized",
        resource_type="customer",
        resource_id=customer.id,
        metadata={
            "anonymization_token": token,
            "identifiers_anonymized": identifiers_count,
            "reason_length": len(reason_cleaned),
            "reason_sha256": hashlib.sha256(reason_cleaned.encode()).hexdigest(),
            "preserved_counts": preserved_counts,
            "manual_review_counts": manual_review_counts,
        },
    )
    session.flush()
    session.commit()

    return {
        "customer_id": customer.id,
        "status": "anonymized",
        "anonymization_token": token,
        "anonymized_at": now,
        "identifiers_anonymized": identifiers_count,
        "preserved_counts": preserved_counts,
        "manual_review_counts": manual_review_counts,
        "notices": list(_ANONYMIZE_NOTICES),
    }
