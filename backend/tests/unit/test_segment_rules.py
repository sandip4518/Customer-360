"""Unit tests for safe rule-based segment AST validation & parameterized SQL compilation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.segments import (
    RfmSegmentDefinition,
    RuleSegmentDefinition,
    SegmentCreateRequest,
)
from app.services.segment_rule_engine import compile_rule_query


@pytest.mark.unit
def test_rule_definition_compiles_all_operators_parameterized() -> None:
    defn = RuleSegmentDefinition.model_validate(
        {
            "version": "1.0",
            "currency_code": "USD",
            "logic": "and",
            "conditions": [
                {"field": "lifecycle_status", "operator": "equals", "value": "active"},
                {"field": "country_code", "operator": "in", "value": ["US", "IN"]},
                {"field": "city", "operator": "not_in", "value": ["Unknown"]},
                {"field": "has_email", "operator": "not_equals", "value": False},
                {"field": "order_count", "operator": "greater_than", "value": 1},
                {"field": "refund_count", "operator": "less_than_or_equal", "value": 2},
                {"field": "net_spend", "operator": "greater_than_or_equal", "value": "100.50"},
                {"field": "avg_order_value", "operator": "less_than", "value": "999.99"},
                {"field": "recency_days", "operator": "between", "value": [0, 90]},
                {"field": "last_activity_at", "operator": "is_not_null"},
                {"field": "days_since_last_activity", "operator": "is_null"},
            ],
        }
    )
    org_id = uuid.uuid4()
    sql, params = compile_rule_query(
        defn,
        organization_id=org_id,
        as_of=datetime(2026, 12, 1, tzinfo=UTC),
        window_start=None,
    )
    assert params["org_id"] == org_id
    assert params["currency_code"] == "USD"
    # No user literals embedded directly into SQL text.
    assert "100.50" not in sql
    assert "Unknown" not in sql
    assert ":p_0" in sql
    assert "BETWEEN" in sql
    assert "IS NULL" in sql
    assert "IS NOT NULL" in sql
    assert "c.lifecycle_status NOT IN ('merged', 'archived')" in sql


@pytest.mark.unit
def test_rule_ast_rejects_sql_injection_and_invalid_structures() -> None:
    # Unallowlisted field
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [
                    {"field": "1=1; DROP TABLE customers;--", "operator": "equals", "value": "x"}
                ],
            }
        )

    # Extra key injection
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "raw_sql": "SELECT 1",
                "conditions": [{"field": "city", "operator": "equals", "value": "NYC"}],
            }
        )

    # Incompatible operator (between on string)
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [{"field": "city", "operator": "between", "value": ["A", "Z"]}],
            }
        )

    # Monetary field without currency_code
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [{"field": "net_spend", "operator": "greater_than", "value": "10"}],
            }
        )

    # Value passed to is_null
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [{"field": "city", "operator": "is_null", "value": "x"}],
            }
        )

    # Exceeding max nesting depth (depth 4 > 3)
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [
                    {
                        "logic": "or",
                        "conditions": [
                            {
                                "logic": "and",
                                "conditions": [
                                    {
                                        "logic": "or",
                                        "conditions": [
                                            {"field": "city", "operator": "equals", "value": "LA"}
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        )

    # Exceeding max predicates (21 > 20)
    with pytest.raises(ValidationError):
        RuleSegmentDefinition.model_validate(
            {
                "logic": "and",
                "conditions": [
                    {"field": "city", "operator": "equals", "value": f"c{i}"} for i in range(21)
                ],
            }
        )

    # Injection string in literal is accepted only as a plain bound string (never SQL syntax)
    evil = RuleSegmentDefinition.model_validate(
        {
            "logic": "and",
            "conditions": [
                {"field": "city", "operator": "equals", "value": "' OR 1=1; DROP TABLE users;--"}
            ],
        }
    )
    sql, params = compile_rule_query(
        evil,
        organization_id=uuid.uuid4(),
        as_of=datetime(2026, 12, 1, tzinfo=UTC),
        window_start=None,
    )
    assert "DROP TABLE" not in sql
    assert params["p_0"] == "' OR 1=1; DROP TABLE users;--"


@pytest.mark.unit
def test_segment_create_contract_enforces_type_rules() -> None:
    # Non-ML must not set model_id
    with pytest.raises(ValidationError):
        SegmentCreateRequest(
            segment_key="bad_rule",
            segment_type="rule",
            model_id=uuid.uuid4(),
            definition={
                "logic": "and",
                "conditions": [{"field": "city", "operator": "is_not_null"}],
            },
        )

    # ml_kmeans requires model_id and cluster_id
    with pytest.raises(ValidationError):
        SegmentCreateRequest(segment_key="bad_ml", segment_type="ml_kmeans")

    # RFM requires currency_code and at least one bound
    with pytest.raises(ValidationError):
        RfmSegmentDefinition.model_validate({"currency_code": "USD"})

    with pytest.raises(ValidationError):
        RfmSegmentDefinition.model_validate(
            {"currency_code": "USD", "recency_min": 50, "recency_max": 10}
        )
