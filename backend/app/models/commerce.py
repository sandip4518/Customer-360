"""Orders, order items, and transactions ORM models (schema foundation for Phase 3+)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Order(Base):
    """Consolidated order header linked to unified customer using exact NUMERIC money."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "source_system_id", "external_order_id", name="uq_orders_source_ext"
        ),
        UniqueConstraint("id", "organization_id", name="uq_orders_id_org"),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_orders_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_orders_source_org",
        ),
        CheckConstraint(
            "order_status IN ('pending', 'paid', 'fulfilled', 'cancelled', "
            "'refunded', 'partially_refunded')",
            name="order_status",
        ),
        CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="order_currency_iso"),
        CheckConstraint("subtotal_amount >= 0", name="order_subtotal_nonneg"),
        CheckConstraint("discount_amount >= 0", name="order_discount_nonneg"),
        CheckConstraint("tax_amount >= 0", name="order_tax_nonneg"),
        CheckConstraint("total_amount >= 0", name="order_total_nonneg"),
        Index("idx_orders_org_customer_date", "organization_id", "customer_id", "ordered_at"),
        Index("idx_orders_org_date", "organization_id", "ordered_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_system_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    external_order_id: Mapped[str] = mapped_column(String(120), nullable=False)
    order_status: Mapped[str] = mapped_column(String(30), nullable=False)
    currency_code: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class OrderItem(Base):
    """Order line-item detail using exact NUMERIC pricing and explicit ISO currency."""

    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "organization_id"],
            ["orders.id", "orders.organization_id"],
            ondelete="RESTRICT",
            name="fk_order_items_order_org",
        ),
        CheckConstraint("quantity > 0", name="order_item_qty_pos"),
        CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="order_item_currency_iso"),
        CheckConstraint("unit_price >= 0", name="order_item_unit_price_nonneg"),
        CheckConstraint("line_total >= 0", name="order_item_line_total_nonneg"),
        Index("idx_order_items_order", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100), nullable=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    currency_code: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Transaction(Base):
    """Financial payments, refunds, chargebacks, and adjustments tied to customers/orders."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_transaction_id",
            name="uq_tx_source_ext",
        ),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_customer_org",
        ),
        ForeignKeyConstraint(
            ["order_id", "organization_id"],
            ["orders.id", "orders.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_order_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_source_org",
        ),
        CheckConstraint(
            "transaction_type IN ('payment', 'refund', 'chargeback', 'adjustment')",
            name="tx_type",
        ),
        CheckConstraint("status IN ('succeeded', 'pending', 'failed')", name="tx_status"),
        CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="tx_currency_iso"),
        CheckConstraint("amount >= 0", name="tx_amount_nonneg"),
        Index("idx_tx_org_customer_date", "organization_id", "customer_id", "occurred_at"),
        Index("idx_tx_org_occurred_at", "organization_id", "occurred_at"),
        Index(
            "idx_tx_org_order_id",
            "organization_id",
            "order_id",
            postgresql_where=text("order_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_system_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    external_transaction_id: Mapped[str] = mapped_column(String(120), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    currency_code: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
