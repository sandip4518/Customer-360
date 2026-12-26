"""Safe parameterized AST-to-SQL compiler for Phase 8 Stage 2 rule-based segments.

Security guarantees:
- Accepts ONLY Pydantic-validated `RuleSegmentDefinition` objects.
- Field names map strictly through a hardcoded allowlist dictionary (`_FIELD_SQL_MAP`).
- Operators emit strictly hardcoded SQL templates.
- Every literal value is passed as a SQLAlchemy named bind parameter (`:p_0`, `:p_1`, ...).
- Zero string interpolation of user input, zero `eval()`, zero `exec()`, zero raw SQL fragments.
- Always scopes strictly to `:org_id` and excludes `merged` / `archived` canonical stubs.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import (
    CANONICAL_CUSTOMER_CTE,
    ELIGIBLE_ORDERS_CTE,
    PREAGG_ORDER_REFUNDS_CTE,
)
from app.schemas.segments import (
    FIELD_TYPES,
    RuleGroup,
    RulePredicate,
    RuleSegmentDefinition,
)

# Hardcoded allowlist mapping rule field names to trusted CTE column expressions.
_FIELD_SQL_MAP: dict[str, str] = {
    "lifecycle_status": "sc.lifecycle_status",
    "country_code": "sc.country_code",
    "city": "sc.city",
    "has_email": "sc.has_email",
    "has_phone": "sc.has_phone",
    "first_seen_at": "sc.first_seen_at",
    "last_activity_at": "sc.last_activity_at",
    "days_since_first_seen": "sc.days_since_first_seen",
    "days_since_last_activity": "sc.days_since_last_activity",
    "order_count": "sc.order_count",
    "net_spend": "sc.net_spend",
    "avg_order_value": "sc.avg_order_value",
    "recency_days": "sc.recency_days",
    "refund_count": "sc.refund_count",
}


class _ParamCollector:
    def __init__(self) -> None:
        self.params: dict[str, Any] = {}
        self._seq = 0

    def bind(self, value: Any, *, field_type: str) -> str:
        name = f"p_{self._seq}"
        self._seq += 1
        if field_type == "decimal":
            self.params[name] = Decimal(str(value))
        elif field_type == "datetime":
            self.params[name] = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        else:
            self.params[name] = value
        return f":{name}"


def _compile_predicate(pred: RulePredicate, collector: _ParamCollector) -> str:
    col = _FIELD_SQL_MAP[pred.field]
    ftype = FIELD_TYPES[pred.field]
    op = pred.operator

    if op == "is_null":
        return f"({col} IS NULL)"
    if op == "is_not_null":
        return f"({col} IS NOT NULL)"
    if op == "equals":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} = {p})"
    if op == "not_equals":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} <> {p})"
    if op == "greater_than":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} > {p})"
    if op == "greater_than_or_equal":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} >= {p})"
    if op == "less_than":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} < {p})"
    if op == "less_than_or_equal":
        p = collector.bind(pred.value, field_type=ftype)
        return f"({col} <= {p})"
    if op in {"in", "not_in"}:
        placeholders = [collector.bind(v, field_type=ftype) for v in pred.value]
        kw = "IN" if op == "in" else "NOT IN"
        return f"({col} {kw} ({', '.join(placeholders)}))"
    if op == "between":
        lo = collector.bind(pred.value[0], field_type=ftype)
        hi = collector.bind(pred.value[1], field_type=ftype)
        return f"({col} BETWEEN {lo} AND {hi})"
    raise ValueError(f"Unsupported operator '{op}'.")


def _compile_group(group: RuleGroup, collector: _ParamCollector) -> str:
    parts: list[str] = []
    for cond in group.conditions:
        if isinstance(cond, RulePredicate):
            parts.append(_compile_predicate(cond, collector))
        else:
            parts.append(_compile_group(cond, collector))
    joiner = " AND " if group.logic == "and" else " OR "
    return f"({joiner.join(parts)})"


def compile_rule_query(
    definition: RuleSegmentDefinition,
    *,
    organization_id: uuid.UUID,
    as_of: datetime,
    window_start: datetime | None,
) -> tuple[str, dict[str, Any]]:
    """Compile a validated rule definition into a tenant-scoped parameterized SELECT."""
    collector = _ParamCollector()
    root = RuleGroup(logic=definition.logic, conditions=definition.conditions)
    where_expr = _compile_group(root, collector)

    params: dict[str, Any] = {
        "org_id": organization_id,
        "as_of": as_of,
        "window_start": window_start,
        "currency_code": definition.currency_code,
        **collector.params,
    }

    sql = f"""
        WITH {CANONICAL_CUSTOMER_CTE},
        {PREAGG_ORDER_REFUNDS_CTE},
        {ELIGIBLE_ORDERS_CTE},
        commerce_agg AS (
            SELECT
                eo.canonical_customer_id AS customer_id,
                COUNT(*)::INT AS order_count,
                SUM(eo.net_order_value)::NUMERIC(14,2) AS net_spend,
                (SUM(eo.net_order_value) / NULLIF(COUNT(*), 0))::NUMERIC(14,2) AS avg_order_value,
                GREATEST(
                    0,
                    FLOOR(EXTRACT(EPOCH FROM (:as_of - MAX(eo.ordered_at))) / 86400.0)
                )::INT AS recency_days,
                SUM(eo.refund_tx_count)::INT AS refund_count
            FROM eligible_orders eo
            WHERE eo.ordered_at <= :as_of
              AND (CAST(:window_start AS TIMESTAMPTZ) IS NULL OR eo.ordered_at >= :window_start)
              AND (
                  CAST(:currency_code AS CHAR(3)) IS NULL
                  OR eo.currency_code = :currency_code
              )
            GROUP BY eo.canonical_customer_id
        ),
        segment_customers AS (
            SELECT
                c.id AS customer_id,
                c.lifecycle_status,
                c.country_code,
                c.city,
                (c.primary_email IS NOT NULL AND c.primary_email <> '') AS has_email,
                (c.primary_phone IS NOT NULL AND c.primary_phone <> '') AS has_phone,
                c.first_seen_at,
                c.last_activity_at,
                GREATEST(
                    0,
                    FLOOR(EXTRACT(EPOCH FROM (:as_of - c.first_seen_at)) / 86400.0)
                )::INT AS days_since_first_seen,
                CASE
                    WHEN c.last_activity_at IS NULL THEN NULL
                    ELSE GREATEST(
                        0,
                        FLOOR(EXTRACT(EPOCH FROM (:as_of - c.last_activity_at)) / 86400.0)
                    )::INT
                END AS days_since_last_activity,
                COALESCE(ca.order_count, 0)::INT AS order_count,
                COALESCE(ca.net_spend, 0.00)::NUMERIC(14,2) AS net_spend,
                ca.avg_order_value,
                ca.recency_days,
                COALESCE(ca.refund_count, 0)::INT AS refund_count
            FROM customers c
            LEFT JOIN commerce_agg ca ON ca.customer_id = c.id
            WHERE c.organization_id = :org_id
              AND c.lifecycle_status NOT IN ('merged', 'archived')
              AND c.first_seen_at <= :as_of
        )
        SELECT sc.customer_id
        FROM segment_customers sc
        WHERE {where_expr}
        ORDER BY sc.customer_id
    """
    return sql, params


def evaluate_rule_segment(
    session: Session,
    *,
    organization_id: uuid.UUID,
    definition: RuleSegmentDefinition,
    as_of: datetime,
    window_start: datetime | None,
) -> list[uuid.UUID]:
    """Execute a validated rule AST safely and return canonical customer UUIDs."""
    sql, params = compile_rule_query(
        definition,
        organization_id=organization_id,
        as_of=as_of,
        window_start=window_start,
    )
    rows = session.execute(text(sql), params).scalars().all()
    return [uuid.UUID(str(r)) if not isinstance(r, uuid.UUID) else r for r in rows]
