"""Centralized validation contracts for all supported Customer 360 dataset types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

FieldType = Literal[
    "string", "email", "phone", "datetime", "decimal", "integer", "currency", "enum"
]


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Validation specification for a single canonical dataset column."""

    name: str
    field_type: FieldType
    required: bool = False
    nullable: bool = True
    max_length: int | None = None
    allow_negative: bool = False
    min_value: int | None = None
    allowed_values: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class DatasetSchema:
    """Contract describing required/optional columns, source ID key, and explicit aliases."""

    dataset_type: str
    source_id_field: str
    fields: dict[str, FieldSpec]
    explicit_aliases: dict[str, str] = field(default_factory=dict)

    @property
    def required_columns(self) -> frozenset[str]:
        return frozenset(name for name, spec in self.fields.items() if spec.required)

    @property
    def optional_columns(self) -> frozenset[str]:
        return frozenset(name for name, spec in self.fields.items() if not spec.required)


def _spec(
    name: str,
    field_type: FieldType,
    *,
    required: bool = False,
    nullable: bool = True,
    max_length: int | None = None,
    allow_negative: bool = False,
    min_value: int | None = None,
    allowed_values: frozenset[str] = frozenset(),
) -> FieldSpec:
    return FieldSpec(
        name=name,
        field_type=field_type,
        required=required,
        nullable=nullable,
        max_length=max_length,
        allow_negative=allow_negative,
        min_value=min_value,
        allowed_values=allowed_values,
    )


def _fields(*specs: FieldSpec) -> dict[str, FieldSpec]:
    return {s.name: s for s in specs}


SCHEMA_REGISTRY: dict[str, DatasetSchema] = {
    "customers": DatasetSchema(
        dataset_type="customers",
        source_id_field="external_id",
        fields=_fields(
            _spec("external_id", "string", required=True, nullable=False, max_length=120),
            _spec("full_name", "string", max_length=200),
            _spec("first_name", "string", max_length=100),
            _spec("last_name", "string", max_length=100),
            _spec("email", "email", max_length=255),
            _spec("phone", "phone", max_length=32),
            _spec("country_code", "string", max_length=2),
            _spec("city", "string", max_length=100),
            _spec("created_at", "datetime"),
        ),
        # Explicit, documented aliases only (never auto-guesses ambiguous names).
        explicit_aliases={
            "customer_id": "external_id",
            "email_address": "email",
            "phone_number": "phone",
        },
    ),
    "orders": DatasetSchema(
        dataset_type="orders",
        source_id_field="external_order_id",
        fields=_fields(
            _spec("external_order_id", "string", required=True, nullable=False, max_length=120),
            _spec("external_customer_id", "string", required=True, nullable=False, max_length=120),
            _spec(
                "order_status",
                "enum",
                required=True,
                nullable=False,
                allowed_values=frozenset(
                    {"pending", "paid", "fulfilled", "cancelled", "refunded", "partially_refunded"}
                ),
            ),
            _spec("currency_code", "currency", required=True, nullable=False),
            _spec("total_amount", "decimal", required=True, nullable=False, allow_negative=False),
            _spec("subtotal_amount", "decimal", allow_negative=False),
            _spec("discount_amount", "decimal", allow_negative=False),
            _spec("tax_amount", "decimal", allow_negative=False),
            _spec("ordered_at", "datetime", required=True, nullable=False),
        ),
        explicit_aliases={"currency": "currency_code", "order_id": "external_order_id"},
    ),
    "order_items": DatasetSchema(
        dataset_type="order_items",
        source_id_field="external_order_item_id",
        fields=_fields(
            _spec(
                "external_order_item_id", "string", required=True, nullable=False, max_length=120
            ),
            _spec("external_order_id", "string", required=True, nullable=False, max_length=120),
            _spec("sku", "string", max_length=100),
            _spec("product_name", "string", required=True, nullable=False, max_length=255),
            _spec("category", "string", max_length=100),
            _spec("quantity", "integer", required=True, nullable=False, min_value=1),
            _spec("currency_code", "currency", required=True, nullable=False),
            _spec("unit_price", "decimal", required=True, nullable=False, allow_negative=False),
            _spec("line_total", "decimal", required=True, nullable=False, allow_negative=False),
        ),
    ),
    "transactions": DatasetSchema(
        dataset_type="transactions",
        source_id_field="external_transaction_id",
        fields=_fields(
            _spec(
                "external_transaction_id", "string", required=True, nullable=False, max_length=120
            ),
            _spec("external_customer_id", "string", required=True, nullable=False, max_length=120),
            _spec("external_order_id", "string", max_length=120),
            _spec(
                "transaction_type",
                "enum",
                required=True,
                nullable=False,
                allowed_values=frozenset({"payment", "refund", "chargeback", "adjustment"}),
            ),
            _spec(
                "status",
                "enum",
                required=True,
                nullable=False,
                allowed_values=frozenset({"succeeded", "pending", "failed"}),
            ),
            _spec("currency_code", "currency", required=True, nullable=False),
            _spec("amount", "decimal", required=True, nullable=False, allow_negative=False),
            _spec("occurred_at", "datetime", required=True, nullable=False),
        ),
    ),
    "support_tickets": DatasetSchema(
        dataset_type="support_tickets",
        source_id_field="external_ticket_id",
        fields=_fields(
            _spec("external_ticket_id", "string", required=True, nullable=False, max_length=120),
            _spec("external_customer_id", "string", required=True, nullable=False, max_length=120),
            _spec("subject", "string", required=True, nullable=False, max_length=255),
            _spec(
                "status",
                "enum",
                required=True,
                nullable=False,
                allowed_values=frozenset({"open", "in_progress", "waiting", "resolved", "closed"}),
            ),
            _spec(
                "priority",
                "enum",
                allowed_values=frozenset({"low", "normal", "high", "urgent"}),
            ),
            _spec("channel", "string", max_length=30),
            _spec("opened_at", "datetime", required=True, nullable=False),
            _spec("resolved_at", "datetime"),
        ),
    ),
    "interactions": DatasetSchema(
        dataset_type="interactions",
        source_id_field="external_interaction_id",
        fields=_fields(
            _spec(
                "external_interaction_id", "string", required=True, nullable=False, max_length=120
            ),
            _spec("external_customer_id", "string", required=True, nullable=False, max_length=120),
            _spec("interaction_type", "string", required=True, nullable=False, max_length=40),
            _spec("channel", "string", max_length=30),
            _spec("content_text", "string", max_length=2000),
            _spec("rating_value", "decimal", allow_negative=False),
            _spec("rating_scale", "string", max_length=20),
            _spec("occurred_at", "datetime", required=True, nullable=False),
        ),
    ),
    "campaign_events": DatasetSchema(
        dataset_type="campaign_events",
        source_id_field="external_event_id",
        fields=_fields(
            _spec("external_event_id", "string", required=True, nullable=False, max_length=120),
            _spec("external_campaign_id", "string", required=True, nullable=False, max_length=120),
            _spec("external_customer_id", "string", required=True, nullable=False, max_length=120),
            _spec(
                "event_type",
                "enum",
                required=True,
                nullable=False,
                allowed_values=frozenset(
                    {
                        "sent",
                        "delivered",
                        "opened",
                        "clicked",
                        "converted",
                        "unsubscribed",
                        "bounced",
                    }
                ),
            ),
            _spec("occurred_at", "datetime", required=True, nullable=False),
        ),
    ),
}

SUPPORTED_DATASET_TYPES = frozenset(SCHEMA_REGISTRY.keys())


def get_dataset_schema(dataset_type: str) -> DatasetSchema:
    """Return schema contract for a normalized dataset type."""
    key = dataset_type.strip().lower()
    schema = SCHEMA_REGISTRY.get(key)
    if schema is None:
        supported = ", ".join(sorted(SUPPORTED_DATASET_TYPES))
        raise ValueError(f"Unsupported dataset_type '{dataset_type}'. Supported: {supported}.")
    return schema
