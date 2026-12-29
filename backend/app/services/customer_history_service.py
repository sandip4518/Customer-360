"""SQL-backed unified Customer 360 history timeline with push-down RBAC & pagination.

Replaces the Phase 4 Python-side capped (`100`/`50`) merge with a single parameterized
PostgreSQL `UNION ALL` query across:
- `ingestion_record`, `order`, `transaction`, `identity_review`, `customer_merge`
- `interaction` (strictly filtered by `visibility = 'workspace'` unless authorized!)
- `followup` (included only when caller holds `followups:read`; internal link masked!)
- `feedback` (included only when caller holds `feedback:read`; dedups linked interaction anchor!)

All authorization predicates, canonical customer resolution (excluding unresolved merged stubs),
and type/channel/date filters execute in PostgreSQL BEFORE `COUNT(*)` and `LIMIT/OFFSET`.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.core.exceptions import ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.services.authorization import TenantPrincipal, require_permission

ALLOWED_HISTORY_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "ingestion_record",
        "order",
        "transaction",
        "identity_review",
        "customer_merge",
        "interaction",
        "followup",
        "feedback",
        "support_ticket",
        "campaign_event",
    }
)


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def query_customer_history(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    event_types: list[str] | None = None,
    channel: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """Return deterministically paginated unified history strictly scoped by org & RBAC."""
    require_permission(principal, Permission.CUSTOMERS_READ)
    org_id = principal.organization_id

    dt_from = _normalize_utc(date_from)
    dt_to = _normalize_utc(date_to)
    if dt_from is not None and dt_to is not None and dt_from > dt_to:
        raise ValidationAppError(message="date_from must be less than or equal to date_to.")

    if event_types:
        selected = {t.strip().lower() for t in event_types if t.strip()}
        invalid = selected - ALLOWED_HISTORY_EVENT_TYPES
        if invalid:
            raise ValidationAppError(
                message=f"Unsupported event_types: {', '.join(sorted(invalid))}."
            )
    else:
        selected = set(ALLOWED_HISTORY_EVENT_TYPES)

    # Confirm customer exists in org & resolve canonical target (excluding unresolved stubs).
    target_row = (
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE}
                SELECT canonical_customer_id, is_unresolved_merge
                FROM canonical_map
                WHERE source_customer_id = :cid
                """
            ),
            {"org_id": org_id, "cid": customer_id},
        )
        .mappings()
        .first()
    )
    if target_row is None:
        raise ResourceNotFoundError(message="Customer not found.")
    if target_row["is_unresolved_merge"]:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
        }
    canonical_id = target_row["canonical_customer_id"]

    can_interactions = principal.has_permission(Permission.INTERACTIONS_READ)
    can_internal = principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)
    can_followups = principal.has_permission(Permission.FOLLOWUPS_READ)
    can_feedback = principal.has_permission(Permission.FEEDBACK_READ)
    can_tickets = principal.has_permission(Permission.SUPPORT_TICKETS_READ)
    can_campaign_events = principal.has_permission(
        Permission.CAMPAIGNS_READ
    ) and principal.has_permission(Permission.CAMPAIGNS_READ_EVENTS)

    branches: list[str] = []
    if "ingestion_record" in selected:
        branches.append(
            """
            SELECT
                'ingestion_record'::TEXT AS event_type,
                ir.id::TEXT AS event_id,
                ir.created_at AS occurred_at,
                NULL::TEXT AS channel,
                ('Ingested row ' || ir.row_number::TEXT || ' (status: ' || ir.validation_status
                    || ')')::TEXT AS summary,
                jsonb_build_object(
                    'batch_id', ir.batch_id::TEXT,
                    'row_number', ir.row_number
                ) AS metadata
            FROM ingestion_records ir
            JOIN resolved_ids ri ON ri.customer_id = ir.resolved_entity_id
            WHERE ir.organization_id = :org_id
              AND ir.resolved_entity_type = 'customer'
            """
        )
    if "order" in selected:
        branches.append(
            """
            SELECT
                'order'::TEXT AS event_type,
                o.id::TEXT AS event_id,
                o.ordered_at AS occurred_at,
                NULL::TEXT AS channel,
                ('Order ' || o.external_order_id || ' (' || o.order_status || ')')::TEXT AS summary,
                jsonb_build_object(
                    'currency_code', o.currency_code,
                    'total_amount', o.total_amount::TEXT
                ) AS metadata
            FROM orders o
            JOIN resolved_ids ri ON ri.customer_id = o.customer_id
            WHERE o.organization_id = :org_id
            """
        )
    if "transaction" in selected:
        branches.append(
            """
            SELECT
                'transaction'::TEXT AS event_type,
                tx.id::TEXT AS event_id,
                tx.occurred_at AS occurred_at,
                NULL::TEXT AS channel,
                (INITCAP(tx.transaction_type) || ' (' || tx.status || ')')::TEXT AS summary,
                jsonb_build_object(
                    'currency_code', tx.currency_code,
                    'amount', tx.amount::TEXT
                ) AS metadata
            FROM transactions tx
            JOIN resolved_ids ri ON ri.customer_id = tx.customer_id
            WHERE tx.organization_id = :org_id
            """
        )
    if "identity_review" in selected:
        branches.append(
            """
            SELECT
                'identity_review'::TEXT AS event_type,
                rev.id::TEXT AS event_id,
                COALESCE(rev.reviewed_at, rev.created_at) AS occurred_at,
                NULL::TEXT AS channel,
                ('Identity review ' || rev.review_type || ' (' || rev.status || ')')::TEXT
                    AS summary,
                jsonb_build_object(
                    'priority', rev.priority,
                    'status', rev.status
                ) AS metadata
            FROM identity_match_reviews rev
            WHERE rev.organization_id = :org_id
              AND (
                  rev.primary_customer_id IN (SELECT customer_id FROM resolved_ids)
                  OR rev.candidate_customer_id IN (SELECT customer_id FROM resolved_ids)
              )
            """
        )
    if "customer_merge" in selected:
        branches.append(
            """
            SELECT
                'customer_merge'::TEXT AS event_type,
                mh.id::TEXT AS event_id,
                mh.created_at AS occurred_at,
                NULL::TEXT AS channel,
                ('Merged (' || mh.merge_strategy || ')'
                    || CASE WHEN mh.is_reversed THEN ' [reversed]' ELSE '' END)::TEXT AS summary,
                jsonb_build_object(
                    'surviving_customer_id', mh.surviving_customer_id::TEXT,
                    'merged_customer_id', mh.merged_customer_id::TEXT,
                    'is_reversed', mh.is_reversed
                ) AS metadata
            FROM customer_merge_history mh
            WHERE mh.organization_id = :org_id
              AND (
                  mh.surviving_customer_id IN (SELECT customer_id FROM resolved_ids)
                  OR mh.merged_customer_id IN (SELECT customer_id FROM resolved_ids)
              )
            """
        )
    if "interaction" in selected and can_interactions:
        vis_clause = "" if can_internal else "AND i.visibility = 'workspace'"
        branches.append(
            f"""
            SELECT
                'interaction'::TEXT AS event_type,
                i.id::TEXT AS event_id,
                i.occurred_at AS occurred_at,
                i.channel::TEXT AS channel,
                COALESCE(
                    NULLIF(i.subject, ''),
                    INITCAP(REPLACE(i.interaction_type, '_', ' '))
                )::TEXT AS summary,
                jsonb_build_object(
                    'interaction_type', i.interaction_type,
                    'visibility', i.visibility,
                    'direction', i.direction,
                    'channel', i.channel
                ) AS metadata
            FROM interactions i
            JOIN resolved_ids ri ON ri.customer_id = i.customer_id
            WHERE i.organization_id = :org_id
              {vis_clause}
              AND NOT EXISTS (
                  SELECT 1 FROM customer_feedback cf
                  WHERE cf.organization_id = i.organization_id
                    AND cf.interaction_id = i.id
              )
            """
        )
    if "followup" in selected and can_followups:
        # Never expose linked interaction_id if it points to an unauthorized internal note.
        interaction_id_expr = (
            "f.interaction_id::TEXT"
            if can_internal
            else """
            CASE
                WHEN f.interaction_id IS NULL THEN NULL
                WHEN EXISTS (
                    SELECT 1 FROM interactions ix
                    WHERE ix.organization_id = f.organization_id
                      AND ix.id = f.interaction_id
                      AND ix.visibility = 'internal_note'
                ) THEN NULL
                ELSE f.interaction_id::TEXT
            END
            """
        )
        branches.append(
            f"""
            SELECT
                'followup'::TEXT AS event_type,
                f.id::TEXT AS event_id,
                f.due_at AS occurred_at,
                NULL::TEXT AS channel,
                ('Follow-up: ' || f.title || ' (' || f.status || ')')::TEXT AS summary,
                jsonb_build_object(
                    'status', f.status,
                    'priority', f.priority,
                    'interaction_id', {interaction_id_expr}
                ) AS metadata
            FROM followups f
            JOIN resolved_ids ri ON ri.customer_id = f.customer_id
            WHERE f.organization_id = :org_id
            """
        )
    if "feedback" in selected and can_feedback:
        branches.append(
            """
            SELECT
                'feedback'::TEXT AS event_type,
                cf.id::TEXT AS event_id,
                cf.collected_at AS occurred_at,
                cf.feedback_source::TEXT AS channel,
                (UPPER(cf.feedback_type) || ' feedback'
                    || COALESCE(' (score ' || cf.score::TEXT || ')', '')
                    || COALESCE(' - ' || cf.nps_category, ''))::TEXT AS summary,
                jsonb_build_object(
                    'feedback_type', cf.feedback_type,
                    'rating_scale', cf.rating_scale,
                    'score', cf.score::TEXT,
                    'nps_category', cf.nps_category,
                    'feedback_source', cf.feedback_source
                ) AS metadata
            FROM customer_feedback cf
            JOIN resolved_ids ri ON ri.customer_id = cf.customer_id
            WHERE cf.organization_id = :org_id
            """
        )
    if "support_ticket" in selected and can_tickets:
        branches.append(
            """
            SELECT
                'support_ticket'::TEXT AS event_type,
                st.id::TEXT AS event_id,
                st.opened_at AS occurred_at,
                st.channel::TEXT AS channel,
                ('Ticket ' || st.ticket_number || ': ' || st.subject
                    || ' (' || st.status || ')')::TEXT AS summary,
                jsonb_build_object(
                    'ticket_number', st.ticket_number,
                    'status', st.status,
                    'priority', st.priority,
                    'category', st.category,
                    'source', COALESCE(st.provenance_json->>'source', 'manual_api')
                ) AS metadata
            FROM support_tickets st
            JOIN resolved_ids ri ON ri.customer_id = st.customer_id
            WHERE st.organization_id = :org_id
            """
        )
    if "campaign_event" in selected and can_campaign_events:
        branches.append(
            """
            SELECT
                'campaign_event'::TEXT AS event_type,
                ce.id::TEXT AS event_id,
                ce.occurred_at AS occurred_at,
                c.campaign_type::TEXT AS channel,
                ('Campaign ' || c.campaign_code || ': ' || INITCAP(ce.event_type))::TEXT AS summary,
                jsonb_build_object(
                    'campaign_id', c.id::TEXT,
                    'campaign_code', c.campaign_code,
                    'campaign_name', c.name,
                    'campaign_type', c.campaign_type,
                    'campaign_event_type', ce.event_type,
                    'source', ce.source
                ) AS metadata
            FROM campaign_events ce
            JOIN campaigns c
              ON c.organization_id = ce.organization_id
             AND c.id = ce.campaign_id
            JOIN resolved_ids ri ON ri.customer_id = ce.customer_id
            WHERE ce.organization_id = :org_id
            """
        )

    if not branches:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
        }

    union_sql = "\nUNION ALL\n".join(branches)
    chan_filter = channel.strip().lower() if channel and channel.strip() else None

    params: dict[str, Any] = {
        "org_id": org_id,
        "canon_id": canonical_id,
        "date_from": dt_from,
        "date_to": dt_to,
        "channel": chan_filter,
        "limit": page_size,
        "offset": (page - 1) * page_size,
    }

    cte_prefix = f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        resolved_ids AS (
            SELECT source_customer_id AS customer_id
            FROM canonical_map
            WHERE canonical_customer_id = :canon_id
              AND NOT is_unresolved_merge
        ),
        unified_events AS (
            {union_sql}
        ),
        filtered_events AS (
            SELECT event_type, event_id, occurred_at, channel, summary, metadata
            FROM unified_events
            WHERE (CAST(:date_from AS TIMESTAMPTZ) IS NULL OR occurred_at >= :date_from)
              AND (CAST(:date_to AS TIMESTAMPTZ) IS NULL OR occurred_at <= :date_to)
              AND (CAST(:channel AS TEXT) IS NULL OR LOWER(COALESCE(channel, '')) = :channel)
        )
    """

    total = int(
        session.execute(
            text(f"{cte_prefix} SELECT COUNT(*)::INT FROM filtered_events"), params
        ).scalar_one()
    )
    rows = (
        session.execute(
            text(
                f"""
                {cte_prefix}
                SELECT event_type, event_id, occurred_at, summary, metadata
                FROM filtered_events
                ORDER BY occurred_at DESC, event_type ASC, event_id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
        .mappings()
        .all()
    )

    items = [
        {
            "event_type": r["event_type"],
            "event_id": r["event_id"],
            "occurred_at": r["occurred_at"],
            "summary": r["summary"],
            "metadata": dict(r["metadata"]) if r["metadata"] else {},
        }
        for r in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }
