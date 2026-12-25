"""Reusable tenant-scoped SQL CTEs guaranteeing canonical identity & zero join multiplication.

Key invariants:
- `canonical_customers` recursive CTE is tenant-scoped, cycle-safe (`path UUID[]`), and bounded
  (`depth < 10`).
- `order_refunds` PRE-AGGREGATES succeeded `refund` + `chargeback` rows by
  `(organization_id, order_id, currency_code)` BEFORE joining to `orders`, preventing join
  multiplication and double deductions.
- Unlinked refunds (`order_id IS NULL`) are reconciled against net revenue / CLV ONLY when the
  canonical customer has at least 1 succeeded `payment` transaction in the same `currency_code`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

# Shared SQL CTE fragments (always parameterized with :org_id, never interpolated!).
CANONICAL_CUSTOMER_CTE = """
canonical_map AS (
    WITH RECURSIVE walk AS (
        SELECT
            c.id AS source_customer_id,
            c.id AS current_id,
            c.merged_into_customer_id AS next_id,
            c.lifecycle_status,
            ARRAY[c.id] AS visited,
            0 AS depth
        FROM customers c
        WHERE c.organization_id = :org_id
        UNION ALL
        SELECT
            w.source_customer_id,
            p.id AS current_id,
            p.merged_into_customer_id AS next_id,
            p.lifecycle_status,
            w.visited || p.id,
            w.depth + 1
        FROM walk w
        JOIN customers p
          ON p.id = w.next_id
         AND p.organization_id = :org_id
        WHERE w.lifecycle_status = 'merged'
          AND w.next_id IS NOT NULL
          AND w.depth < 10
          AND NOT (p.id = ANY(w.visited))
    )
    SELECT DISTINCT ON (source_customer_id)
        source_customer_id,
        current_id AS canonical_customer_id,
        lifecycle_status AS canonical_lifecycle_status,
        depth AS resolution_depth,
        (lifecycle_status = 'merged') AS is_unresolved_merge
    FROM walk
    ORDER BY source_customer_id, depth DESC
)
"""

PREAGG_ORDER_REFUNDS_CTE = """
order_refunds AS (
    SELECT
        t.organization_id,
        t.order_id,
        t.currency_code,
        SUM(t.amount)::NUMERIC(14,2) AS refunded_amount,
        COUNT(*)::INT AS refund_tx_count
    FROM transactions t
    WHERE t.organization_id = :org_id
      AND t.order_id IS NOT NULL
      AND t.status = 'succeeded'
      AND t.transaction_type IN ('refund', 'chargeback')
    GROUP BY t.organization_id, t.order_id, t.currency_code
)
"""

ELIGIBLE_ORDERS_CTE = """
eligible_orders AS (
    SELECT
        o.id AS order_id,
        cm.canonical_customer_id,
        cm.is_unresolved_merge,
        o.currency_code,
        o.order_status,
        o.total_amount,
        COALESCE(r.refunded_amount, 0.00)::NUMERIC(14,2) AS linked_refund_amount,
        (o.total_amount - COALESCE(r.refunded_amount, 0.00))::NUMERIC(14,2) AS net_order_value,
        COALESCE(r.refund_tx_count, 0) AS refund_tx_count,
        o.ordered_at
    FROM orders o
    JOIN canonical_map cm
      ON cm.source_customer_id = o.customer_id
    LEFT JOIN order_refunds r
      ON r.organization_id = o.organization_id
     AND r.order_id = o.id
     AND r.currency_code = o.currency_code
    WHERE o.organization_id = :org_id
      AND o.order_status IN ('paid', 'fulfilled', 'partially_refunded')
      AND (o.total_amount - COALESCE(r.refunded_amount, 0.00)) > 0
)
"""

CUSTOMER_HAS_PAYMENT_CTE = """
customer_has_payment AS (
    SELECT
        cm.canonical_customer_id,
        t.currency_code,
        MIN(t.occurred_at) AS first_payment_at
    FROM transactions t
    JOIN canonical_map cm
      ON cm.source_customer_id = t.customer_id
    WHERE t.organization_id = :org_id
      AND t.status = 'succeeded'
      AND t.transaction_type = 'payment'
    GROUP BY cm.canonical_customer_id, t.currency_code
)
"""

RECONCILED_TX_CTE = """
reconciled_tx AS (
    SELECT
        t.id AS tx_id,
        cm.canonical_customer_id,
        cm.is_unresolved_merge,
        t.order_id,
        t.currency_code,
        t.transaction_type,
        t.occurred_at,
        CASE
            WHEN t.transaction_type = 'payment' THEN t.amount
            WHEN t.transaction_type IN ('refund', 'chargeback')
                 AND (
                     t.order_id IS NOT NULL
                     OR (
                         chp.canonical_customer_id IS NOT NULL
                         AND chp.first_payment_at <= t.occurred_at
                     )
                 )
                THEN -t.amount
            ELSE 0.00
        END::NUMERIC(14,2) AS signed_amount,
        CASE
            WHEN t.transaction_type IN ('refund', 'chargeback')
                 AND t.order_id IS NULL
                 AND (
                     chp.canonical_customer_id IS NULL
                     OR chp.first_payment_at > t.occurred_at
                 )
                THEN true
            ELSE false
        END AS is_orphan_unlinked_refund
    FROM transactions t
    JOIN canonical_map cm
      ON cm.source_customer_id = t.customer_id
    LEFT JOIN customer_has_payment chp
      ON chp.canonical_customer_id = cm.canonical_customer_id
     AND chp.currency_code = t.currency_code
    WHERE t.organization_id = :org_id
      AND t.status = 'succeeded'
      AND t.transaction_type IN ('payment', 'refund', 'chargeback')
)
"""


def collect_data_quality_warnings(
    session: Session,
    *,
    organization_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    currency: str | None = None,
) -> list[dict[str, Any]]:
    """Compute exact tenant-scoped financial & identity reconciliation warnings."""
    params: dict[str, Any] = {
        "org_id": organization_id,
        "start_at": start_at,
        "end_at": end_at,
        "currency": currency,
    }
    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {CUSTOMER_HAS_PAYMENT_CTE}
        SELECT
            (
                SELECT COUNT(*)::INT FROM orders o
                LEFT JOIN order_refunds r
                  ON r.organization_id = o.organization_id
                 AND r.order_id = o.id
                 AND r.currency_code = o.currency_code
                WHERE o.organization_id = :org_id
                  AND o.order_status = 'partially_refunded'
                  AND COALESCE(r.refund_tx_count, 0) = 0
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR o.currency_code = :currency)
            ) AS partial_refund_without_tx,
            (
                SELECT COUNT(*)::INT FROM orders o
                JOIN order_refunds r
                  ON r.organization_id = o.organization_id
                 AND r.order_id = o.id
                 AND r.currency_code = o.currency_code
                WHERE o.organization_id = :org_id
                  AND o.order_status IN ('paid', 'fulfilled', 'partially_refunded')
                  AND r.refunded_amount >= o.total_amount
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR o.currency_code = :currency)
            ) AS refund_exceeds_order_total,
            (
                SELECT COUNT(*)::INT FROM transactions t
                WHERE t.organization_id = :org_id
                  AND t.status = 'succeeded'
                  AND t.transaction_type IN ('refund', 'chargeback')
                  AND t.order_id IS NULL
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR t.currency_code = :currency)
            ) AS unlinked_refunds,
            (
                SELECT COUNT(*)::INT FROM transactions t
                JOIN canonical_map cm ON cm.source_customer_id = t.customer_id
                LEFT JOIN customer_has_payment chp
                  ON chp.canonical_customer_id = cm.canonical_customer_id
                 AND chp.currency_code = t.currency_code
                WHERE t.organization_id = :org_id
                  AND t.status = 'succeeded'
                  AND t.transaction_type IN ('refund', 'chargeback')
                  AND t.order_id IS NULL
                  AND (
                      chp.canonical_customer_id IS NULL
                      OR chp.first_payment_at > t.occurred_at
                  )
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR t.currency_code = :currency)
            ) AS unlinked_refunds_no_payment,
            (
                SELECT COUNT(*)::INT FROM transactions t
                WHERE t.organization_id = :org_id
                  AND t.transaction_type = 'adjustment'
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR t.occurred_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR t.currency_code = :currency)
            ) AS adjustments_excluded,
            (
                SELECT COUNT(*)::INT FROM orders o
                WHERE o.organization_id = :org_id
                  AND o.order_status IN ('paid', 'fulfilled')
                  AND NOT EXISTS (
                      SELECT 1 FROM transactions t
                      WHERE t.organization_id = o.organization_id
                        AND t.order_id = o.id
                        AND t.status = 'succeeded'
                        AND t.transaction_type = 'payment'
                  )
                  AND (CAST(:start_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at >= :start_at)
                  AND (CAST(:end_at AS TIMESTAMPTZ) IS NULL OR o.ordered_at <= :end_at)
                  AND (CAST(:currency AS CHAR(3)) IS NULL OR o.currency_code = :currency)
            ) AS orders_without_payment_tx,
            (
                SELECT COUNT(*)::INT FROM transactions t
                JOIN customers c ON c.id = t.customer_id AND c.organization_id = t.organization_id
                WHERE t.organization_id = :org_id
                  AND c.lifecycle_status = 'merged'
            ) AS tx_on_merged_ids,
            (
                SELECT COUNT(*)::INT FROM canonical_map
                WHERE is_unresolved_merge = true
            ) AS unresolved_merge_chains
        """
    )
    row = session.execute(sql, params).mappings().one()
    warnings: list[dict[str, Any]] = []
    checks = [
        (
            "PARTIAL_REFUND_WITHOUT_TX",
            int(row["partial_refund_without_tx"]),
            "Partially refunded order(s) have no linked succeeded refund/chargeback transaction.",
        ),
        (
            "REFUND_EXCEEDS_ORDER_TOTAL",
            int(row["refund_exceeds_order_total"]),
            "Order(s) fully reversed by linked refunds/chargebacks; "
            "excluded from AOV/RPR/retention.",
        ),
        (
            "UNLINKED_REFUND",
            int(row["unlinked_refunds"]),
            "Succeeded refund/chargeback transaction(s) have no order_id "
            "(applied at customer level).",
        ),
        (
            "UNLINKED_REFUND_NO_PRIOR_PAYMENT",
            int(row["unlinked_refunds_no_payment"]),
            "Unlinked refund/chargeback(s) lack a succeeded payment in same currency; "
            "excluded from net deduction.",
        ),
        (
            "ADJUSTMENT_SIGN_AMBIGUOUS",
            int(row["adjustments_excluded"]),
            "Adjustment transaction(s) excluded because amount >= 0 carries no debit/credit sign.",
        ),
        (
            "ORDER_WITHOUT_PAYMENT_TX",
            int(row["orders_without_payment_tx"]),
            "Paid/fulfilled order(s) lack a linked succeeded payment transaction.",
        ),
        (
            "TRANSACTIONS_ON_MERGED_IDS",
            int(row["tx_on_merged_ids"]),
            "Transaction(s) reference merged customer IDs; resolved via canonical CTE.",
        ),
        (
            "UNRESOLVED_MERGE_CHAIN",
            int(row["unresolved_merge_chains"]),
            "Merged customer(s) could not resolve to a non-merged canonical profile "
            "(cycle, chain depth > 10, or missing target); excluded from customer attribution.",
        ),
    ]
    for code, count, message in checks:
        if count > 0:
            warnings.append({"code": code, "count": count, "message": message})
    return warnings
