"""Tenant-scoped SQLAlchemy -> Stage 3 ML feature input adapter (zero duplicated math)."""

from __future__ import annotations

import uuid
from datetime import datetime

from customer360_ml.contracts.status import DatasetProvenance, ModelType
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.prediction import InferenceFeaturePrepResult, prepare_inference_features
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.models.commerce import Order, Transaction
from app.models.customer import Customer


def load_and_prepare_inference_features(
    session: Session,
    *,
    organization_id: uuid.UUID,
    dataset_id: str,
    model_type: str,
    currency_code: str,
    observation_cutoff: datetime,
    lookback_days: int,
    requested_customer_ids: list[uuid.UUID],
) -> InferenceFeaturePrepResult:
    """Load strictly tenant-scoped records <= T0 and delegate features to Stage 3 builders.

    Uses the Phase 6 canonical_map CTE (cycle-safe, bounded depth < 10) to include any merged
    customer IDs that resolve into the requested canonical customers so historical orders and
    transactions are attributed accurately without leaking future events (> T0).
    """
    req_ids_str = [str(cid) for cid in dict.fromkeys(requested_customer_ids)]
    req_ids_uuid = [uuid.UUID(s) for s in req_ids_str]

    # Resolve all source customer IDs (self + merged stubs) belonging to the requested set.
    cte_sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE}
        SELECT source_customer_id, canonical_customer_id
        FROM canonical_map
        WHERE canonical_customer_id = ANY(:req_ids)
           OR source_customer_id = ANY(:req_ids)
        """
    )
    rows_map = session.execute(
        cte_sql,
        {"org_id": organization_id, "req_ids": req_ids_uuid},
    ).all()

    related_ids: set[uuid.UUID] = set(req_ids_uuid)
    for src_id, canon_id in rows_map:
        related_ids.add(src_id)
        related_ids.add(canon_id)

    db_customers = (
        session.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.id.in_(related_ids),
            )
        )
        .scalars()
        .all()
    )

    # Hard SQL point-in-time bound: zero rows strictly after observation_cutoff leave Postgres.
    db_orders = (
        session.execute(
            select(Order).where(
                Order.organization_id == organization_id,
                Order.customer_id.in_(related_ids),
                Order.ordered_at <= observation_cutoff,
            )
        )
        .scalars()
        .all()
    )
    db_transactions = (
        session.execute(
            select(Transaction).where(
                Transaction.organization_id == organization_id,
                Transaction.customer_id.in_(related_ids),
                Transaction.occurred_at <= observation_cutoff,
            )
        )
        .scalars()
        .all()
    )

    customers = [
        CustomerRecord(
            customer_id=str(c.id),
            organization_id=str(c.organization_id),
            lifecycle_status=c.lifecycle_status,
            first_seen_at=c.first_seen_at,
            merged_into_customer_id=(
                str(c.merged_into_customer_id) if c.merged_into_customer_id else None
            ),
        )
        for c in db_customers
    ]
    orders = [
        OrderRecord(
            order_id=str(o.id),
            organization_id=str(o.organization_id),
            customer_id=str(o.customer_id),
            source_system_id=str(o.source_system_id),
            external_order_id=o.external_order_id,
            order_status=o.order_status,
            currency_code=o.currency_code,
            total_amount=o.total_amount,
            ordered_at=o.ordered_at,
        )
        for o in db_orders
    ]
    transactions = [
        TransactionRecord(
            transaction_id=str(t.id),
            organization_id=str(t.organization_id),
            customer_id=str(t.customer_id),
            source_system_id=str(t.source_system_id),
            external_transaction_id=t.external_transaction_id,
            transaction_type=t.transaction_type,
            status=t.status,
            currency_code=t.currency_code,
            amount=t.amount,
            occurred_at=t.occurred_at,
            order_id=str(t.order_id) if t.order_id else None,
        )
        for t in db_transactions
    ]

    return prepare_inference_features(
        dataset_id=dataset_id,
        organization_id=str(organization_id),
        model_type=ModelType(model_type),
        currency_code=currency_code,
        observation_cutoff=observation_cutoff,
        lookback_days=lookback_days,
        requested_customer_ids=req_ids_str,
        customers=customers,
        orders=orders,
        transactions=transactions,
        provenance=DatasetProvenance.PRODUCTION,
    )
