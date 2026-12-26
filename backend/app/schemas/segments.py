"""Strict Pydantic v2 schemas for unified Phase 8 Stage 2 customer segmentation."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SegmentTypeStr = Literal["ml_kmeans", "rfm", "rule", "static"]
SegmentLifecycleStatus = Literal["draft", "active", "archived"]
RuleLogic = Literal["and", "or"]
RuleOperator = Literal[
    "equals",
    "not_equals",
    "greater_than",
    "greater_than_or_equal",
    "less_than",
    "less_than_or_equal",
    "in",
    "not_in",
    "between",
    "is_null",
    "is_not_null",
]
RuleFieldName = Literal[
    "lifecycle_status",
    "country_code",
    "city",
    "has_email",
    "has_phone",
    "first_seen_at",
    "last_activity_at",
    "days_since_first_seen",
    "days_since_last_activity",
    "order_count",
    "net_spend",
    "avg_order_value",
    "recency_days",
    "refund_count",
]

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_SEGMENT_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]$")

MAX_RULE_DEPTH = 3
MAX_RULE_PREDICATES = 20
MAX_LIST_VALUES = 50

MONETARY_RULE_FIELDS: frozenset[str] = frozenset({"net_spend", "avg_order_value"})
FIELD_TYPES: dict[str, str] = {
    "lifecycle_status": "enum",
    "country_code": "string",
    "city": "string",
    "has_email": "boolean",
    "has_phone": "boolean",
    "first_seen_at": "datetime",
    "last_activity_at": "datetime",
    "days_since_first_seen": "integer",
    "days_since_last_activity": "integer",
    "order_count": "integer",
    "net_spend": "decimal",
    "avg_order_value": "decimal",
    "recency_days": "integer",
    "refund_count": "integer",
}
ALLOWED_LIFECYCLE_FILTER_VALUES: frozenset[str] = frozenset({"active", "inactive", "anonymized"})

_OPERATORS_BY_TYPE: dict[str, frozenset[str]] = {
    "string": frozenset({"equals", "not_equals", "in", "not_in", "is_null", "is_not_null"}),
    "enum": frozenset({"equals", "not_equals", "in", "not_in", "is_null", "is_not_null"}),
    "boolean": frozenset({"equals", "not_equals", "is_null", "is_not_null"}),
    "integer": frozenset(
        {
            "equals",
            "not_equals",
            "greater_than",
            "greater_than_or_equal",
            "less_than",
            "less_than_or_equal",
            "in",
            "not_in",
            "between",
            "is_null",
            "is_not_null",
        }
    ),
    "decimal": frozenset(
        {
            "equals",
            "not_equals",
            "greater_than",
            "greater_than_or_equal",
            "less_than",
            "less_than_or_equal",
            "between",
            "is_null",
            "is_not_null",
        }
    ),
    "datetime": frozenset(
        {
            "equals",
            "not_equals",
            "greater_than",
            "greater_than_or_equal",
            "less_than",
            "less_than_or_equal",
            "between",
            "is_null",
            "is_not_null",
        }
    ),
}


def _validate_iso_currency(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().upper()
    if not _ISO_CURRENCY_RE.match(cleaned):
        raise ValueError("currency_code must be a 3-letter ISO 4217 code.")
    return cleaned


def _coerce_scalar_check(field_name: str, field_type: str, val: Any) -> Any:
    if val is None:
        raise ValueError(f"Null literal is not valid for field '{field_name}'.")
    if field_type == "boolean":
        if not isinstance(val, bool):
            raise ValueError(f"Field '{field_name}' requires a boolean value.")
        return val
    if field_type == "integer":
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f"Field '{field_name}' requires an integer value.")
        return val
    if field_type == "decimal":
        if isinstance(val, bool) or not isinstance(val, (int, float, str, Decimal)):
            raise ValueError(f"Field '{field_name}' requires a numeric decimal value.")
        try:
            dec = Decimal(str(val))
        except Exception as exc:
            raise ValueError(f"Field '{field_name}' requires a valid decimal literal.") from exc
        if not dec.is_finite():
            raise ValueError(f"Field '{field_name}' decimal value must be finite.")
        return str(dec)
    if field_type == "datetime":
        if not isinstance(val, str):
            raise ValueError(f"Field '{field_name}' requires an ISO-8601 UTC timestamp string.")
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                f"Field '{field_name}' requires a valid ISO-8601 UTC timestamp."
            ) from exc
        if dt.tzinfo is None:
            raise ValueError(f"Field '{field_name}' timestamp must include timezone offset / Z.")
        return dt.isoformat()
    # string / enum
    if not isinstance(val, str):
        raise ValueError(f"Field '{field_name}' requires a string value.")
    cleaned = val.strip()
    if not cleaned or len(cleaned) > 120:
        raise ValueError(f"Field '{field_name}' string must be 1..120 characters.")
    if field_name == "lifecycle_status" and cleaned not in ALLOWED_LIFECYCLE_FILTER_VALUES:
        allowed = ", ".join(sorted(ALLOWED_LIFECYCLE_FILTER_VALUES))
        raise ValueError(f"lifecycle_status must be one of: {allowed}.")
    if field_name == "country_code":
        cleaned = cleaned.upper()
        if len(cleaned) != 2 or not cleaned.isalpha():
            raise ValueError("country_code must be a 2-letter ISO code.")
    return cleaned


class RulePredicate(BaseModel):
    """Single safe typed predicate against an allowlisted segment field."""

    model_config = ConfigDict(extra="forbid")

    field: RuleFieldName
    operator: RuleOperator
    value: Any = None

    @model_validator(mode="after")
    def validate_field_and_operator(self) -> RulePredicate:
        ftype = FIELD_TYPES[self.field]
        allowed_ops = _OPERATORS_BY_TYPE[ftype]
        if self.operator not in allowed_ops:
            raise ValueError(
                f"Operator '{self.operator}' is not permitted for field '{self.field}' ({ftype})."
            )
        if self.operator in {"is_null", "is_not_null"}:
            if self.value is not None:
                raise ValueError(f"Operator '{self.operator}' must omit value (set null).")
            return self
        if self.operator in {"in", "not_in"}:
            if not isinstance(self.value, list) or not (1 <= len(self.value) <= MAX_LIST_VALUES):
                raise ValueError(
                    f"Operator '{self.operator}' requires a list of 1..{MAX_LIST_VALUES} values."
                )
            self.value = [_coerce_scalar_check(self.field, ftype, v) for v in self.value]
            return self
        if self.operator == "between":
            if not isinstance(self.value, list) or len(self.value) != 2:
                raise ValueError("Operator 'between' requires a 2-element [low, high] list.")
            low = _coerce_scalar_check(self.field, ftype, self.value[0])
            high = _coerce_scalar_check(self.field, ftype, self.value[1])
            if (ftype == "decimal" and Decimal(low) > Decimal(high)) or (
                ftype == "integer" and low > high
            ):
                raise ValueError("'between' lower bound must be <= upper bound.")
            elif ftype == "datetime" and datetime.fromisoformat(low) > datetime.fromisoformat(high):
                raise ValueError("'between' lower timestamp must be <= upper timestamp.")
            self.value = [low, high]
            return self
        self.value = _coerce_scalar_check(self.field, ftype, self.value)
        return self


class RuleGroup(BaseModel):
    """Bounded AND/OR group containing predicates or nested groups."""

    model_config = ConfigDict(extra="forbid")

    logic: RuleLogic = "and"
    conditions: list[RuleCondition] = Field(min_length=1, max_length=MAX_RULE_PREDICATES)


RuleCondition = Annotated[RulePredicate | RuleGroup, Field()]
RuleGroup.model_rebuild()


def _walk_rule_tree(node: RuleGroup, *, depth: int) -> tuple[int, set[str]]:
    if depth > MAX_RULE_DEPTH:
        raise ValueError(f"Rule nesting depth exceeds maximum of {MAX_RULE_DEPTH}.")
    count = 0
    fields_used: set[str] = set()
    for cond in node.conditions:
        if isinstance(cond, RulePredicate):
            count += 1
            fields_used.add(cond.field)
        else:
            sub_count, sub_fields = _walk_rule_tree(cond, depth=depth + 1)
            count += sub_count
            fields_used.update(sub_fields)
        if count > MAX_RULE_PREDICATES:
            raise ValueError(f"Rule predicate count exceeds maximum of {MAX_RULE_PREDICATES}.")
    return count, fields_used


class RuleSegmentDefinition(BaseModel):
    """Versioned, strictly validated rule-based segment definition."""

    model_config = ConfigDict(extra="forbid")

    version: Literal["1.0"] = "1.0"
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    lookback_days: int | None = Field(default=None, ge=1, le=3650)
    logic: RuleLogic = "and"
    conditions: list[RuleCondition] = Field(min_length=1, max_length=MAX_RULE_PREDICATES)

    @field_validator("currency_code")
    @classmethod
    def check_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)

    @model_validator(mode="after")
    def validate_complexity_and_currency(self) -> RuleSegmentDefinition:
        root = RuleGroup(logic=self.logic, conditions=self.conditions)
        _, fields_used = _walk_rule_tree(root, depth=1)
        if fields_used.intersection(MONETARY_RULE_FIELDS) and not self.currency_code:
            raise ValueError(
                "Monetary rule fields (net_spend, avg_order_value) require currency_code."
            )
        return self


class RfmSegmentDefinition(BaseModel):
    """Explicit numeric/score business criteria over Phase 6 single-currency RFM output."""

    model_config = ConfigDict(extra="forbid")

    version: Literal["1.0"] = "1.0"
    currency_code: str = Field(min_length=3, max_length=3)
    lookback_days: int | None = Field(default=365, ge=1, le=3650)
    recency_min: int | None = Field(default=None, ge=0)
    recency_max: int | None = Field(default=None, ge=0)
    frequency_min: int | None = Field(default=None, ge=1)
    frequency_max: int | None = Field(default=None, ge=1)
    monetary_min: Decimal | None = Field(default=None)
    monetary_max: Decimal | None = Field(default=None)
    r_score_min: int | None = Field(default=None, ge=1, le=5)
    r_score_max: int | None = Field(default=None, ge=1, le=5)
    f_score_min: int | None = Field(default=None, ge=1, le=5)
    f_score_max: int | None = Field(default=None, ge=1, le=5)
    m_score_min: int | None = Field(default=None, ge=1, le=5)
    m_score_max: int | None = Field(default=None, ge=1, le=5)

    @field_validator("currency_code")
    @classmethod
    def check_currency(cls, value: str) -> str:
        res = _validate_iso_currency(value)
        assert res is not None
        return res

    @model_validator(mode="after")
    def validate_ranges(self) -> RfmSegmentDefinition:
        pairs = [
            ("recency", self.recency_min, self.recency_max),
            ("frequency", self.frequency_min, self.frequency_max),
            ("monetary", self.monetary_min, self.monetary_max),
            ("r_score", self.r_score_min, self.r_score_max),
            ("f_score", self.f_score_min, self.f_score_max),
            ("m_score", self.m_score_min, self.m_score_max),
        ]
        for label, lo, hi in pairs:
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"{label}_min must be <= {label}_max.")
        if all(
            v is None
            for v in (
                self.recency_min,
                self.recency_max,
                self.frequency_min,
                self.frequency_max,
                self.monetary_min,
                self.monetary_max,
                self.r_score_min,
                self.r_score_max,
                self.f_score_min,
                self.f_score_max,
                self.m_score_min,
                self.m_score_max,
            )
        ):
            raise ValueError("RFM segment definition must specify at least one bound.")
        return self


class SegmentCreateRequest(BaseModel):
    """Create a unified segment (`ml_kmeans`, `rfm`, `rule`, or `static`)."""

    model_config = ConfigDict(extra="forbid")

    segment_key: str = Field(min_length=3, max_length=64)
    segment_type: SegmentTypeStr
    display_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    model_id: uuid.UUID | None = None
    cluster_id: int | None = Field(default=None, ge=0, le=99)
    definition: dict[str, Any] = Field(default_factory=dict)
    initial_customer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    lifecycle_status: SegmentLifecycleStatus = "active"

    @field_validator("segment_key")
    @classmethod
    def check_key(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SEGMENT_KEY_RE.match(cleaned):
            raise ValueError(
                "segment_key must be 3..64 lowercase alphanumeric chars with '-' or '_'."
            )
        return cleaned

    @field_validator("currency_code")
    @classmethod
    def check_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)

    @model_validator(mode="after")
    def validate_by_type(self) -> SegmentCreateRequest:
        if self.segment_type == "ml_kmeans":
            if self.model_id is None:
                raise ValueError("ml_kmeans segment requires a valid model_id.")
            if self.initial_customer_ids:
                raise ValueError("ml_kmeans segment cannot accept initial_customer_ids.")
            if self.cluster_id is None:
                raise ValueError("ml_kmeans segment requires cluster_id (neutral cluster index).")
            if not self.definition:
                self.definition = {"version": "1.0", "cluster_id": self.cluster_id}
            elif "cluster_id" not in self.definition:
                self.definition = {**self.definition, "cluster_id": self.cluster_id}
            return self

        if self.model_id is not None:
            raise ValueError(f"Non-ML segment type '{self.segment_type}' must not set model_id.")
        if self.cluster_id is not None:
            raise ValueError(f"Non-ML segment type '{self.segment_type}' must not set cluster_id.")

        if self.segment_type == "rfm":
            parsed_rfm = RfmSegmentDefinition.model_validate(
                {
                    **self.definition,
                    "currency_code": self.currency_code or self.definition.get("currency_code"),
                }
            )
            self.currency_code = parsed_rfm.currency_code
            self.definition = parsed_rfm.model_dump(mode="json")
            if self.initial_customer_ids:
                raise ValueError("rfm segment cannot accept initial_customer_ids.")
        elif self.segment_type == "rule":
            parsed_rule = RuleSegmentDefinition.model_validate(
                {
                    **self.definition,
                    **(
                        {"currency_code": self.currency_code}
                        if self.currency_code is not None and "currency_code" not in self.definition
                        else {}
                    ),
                }
            )
            if parsed_rule.currency_code:
                self.currency_code = parsed_rule.currency_code
            self.definition = parsed_rule.model_dump(mode="json")
            if self.initial_customer_ids:
                raise ValueError("rule segment cannot accept initial_customer_ids.")
        else:
            # static
            if self.definition and set(self.definition.keys()) - {"version", "notes"}:
                raise ValueError("static segment definition accepts only optional version/notes.")
            self.definition = {"version": "1.0", **self.definition}
        return self


class SegmentUpdateRequest(BaseModel):
    """Update segment metadata, lifecycle status, or business definition."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    definition: dict[str, Any] | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    lifecycle_status: SegmentLifecycleStatus | None = None
    is_active: bool | None = None

    @field_validator("currency_code")
    @classmethod
    def check_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class SegmentRefreshRequest(BaseModel):
    """Optional explicit parameters for a synchronous, transactional segment refresh."""

    model_config = ConfigDict(extra="forbid")

    observation_cutoff: datetime | None = None
    model_id: uuid.UUID | None = None

    @field_validator("observation_cutoff")
    @classmethod
    def validate_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("observation_cutoff must be timezone-aware (UTC).")
        return value


class StaticMembersAddRequest(BaseModel):
    """Add canonical customer UUIDs to a static segment."""

    model_config = ConfigDict(extra="forbid")

    customer_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    reason: str | None = Field(default=None, max_length=255)


class StaticMemberRemoveRequest(BaseModel):
    """Optional audit rationale when soft-removing a member from a static segment."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=255)


class UnifiedSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    model_id: uuid.UUID | None
    segment_type: str
    segment_key: str
    display_name: str | None
    description: str | None
    definition_json: dict[str, Any]
    segment_profile_json: dict[str, Any]
    currency_code: str | None
    snapshot_version: int
    is_current: bool
    is_active: bool
    lifecycle_status: str
    member_count: int
    last_refreshed_at: datetime | None
    created_by_user_id: uuid.UUID | None
    updated_by_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class PaginatedUnifiedSegmentsResponse(BaseModel):
    items: list[UnifiedSegmentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UnifiedSegmentMemberResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    segment_id: uuid.UUID
    model_id: uuid.UUID | None
    customer_id: uuid.UUID
    customer_name: str | None = None
    customer_lifecycle_status: str | None = None
    snapshot_version: int
    is_current: bool
    removed_at: datetime | None
    source_type: str
    added_by_user_id: uuid.UUID | None
    assignment_metadata_json: dict[str, Any]
    assigned_at: datetime


class PaginatedUnifiedSegmentMembersResponse(BaseModel):
    items: list[UnifiedSegmentMemberResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SegmentSnapshotSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    segment_key: str
    segment_type: str
    model_id: uuid.UUID | None
    snapshot_version: int
    is_current: bool
    lifecycle_status: str
    member_count: int
    currency_code: str | None
    last_refreshed_at: datetime | None
    created_by_user_id: uuid.UUID | None
    created_at: datetime
    segment_profile_json: dict[str, Any]


class SegmentRefreshResponse(BaseModel):
    segment: UnifiedSegmentResponse
    previous_segment_id: uuid.UUID | None
    previous_member_count: int
    added_count: int
    removed_count: int
    retained_count: int
    status: Literal["refreshed", "insufficient_data"]
    message: str | None = None


class StaticMembersMutationResponse(BaseModel):
    segment_id: uuid.UUID
    added_count: int
    skipped_duplicates: int
    resolved_from_merged: int
    member_count: int


class SegmentCurrencyStatistics(BaseModel):
    currency_code: str
    purchasing_customers: int
    eligible_order_count: int
    net_revenue: Decimal
    aov: Decimal | None
    avg_historical_clv: Decimal


class SegmentStatisticsResponse(BaseModel):
    segment_id: uuid.UUID
    segment_key: str
    segment_type: str
    snapshot_version: int
    is_current: bool
    current_member_count: int
    historical_member_count: int
    active_member_count: int
    inactive_member_count: int
    anonymized_member_count: int
    merged_excluded_count: int
    currency_stats: list[SegmentCurrencyStatistics]
    availability: Literal["available", "insufficient_data"]
