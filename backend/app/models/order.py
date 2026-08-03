import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Order(Base):
    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(
            """
            (
                idempotency_key IS NULL
                AND request_fingerprint IS NULL
            )
            OR
            (
                idempotency_key IS NOT NULL
                AND char_length(
                    idempotency_key
                ) BETWEEN 16 AND 128
                AND request_fingerprint IS NOT NULL
                AND char_length(
                    request_fingerprint
                ) = 64
            )
            """,
            name=(
                "ck_orders_"
                "idempotency_fields_valid"
            ),
        ),
        Index(
            (
                "uq_orders_store_id_"
                "idempotency_key"
            ),
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text(
                "idempotency_key IS NOT NULL"
            ),
        ),
        CheckConstraint(
            "payment_status IN ("
            "'pending', 'paid', 'failed', "
            "'partially_refunded', 'refunded'"
            ")",
            name="ck_orders_payment_status_valid",
        ),
        CheckConstraint(
            "fulfillment_status IN ("
            "'not_started', 'awaiting_fulfillment', "
            "'awaiting_customer_information', "
            "'awaiting_customer_action', 'awaiting_invitation', "
            "'awaiting_account_setup', 'awaiting_number_assignment', "
            "'awaiting_sign_in_code', 'awaiting_verification_code', "
            "'processing', 'automatically_fulfilled', 'delivered', "
            "'completed', 'failed', 'cancelled'"
            ")",
            name="ck_orders_fulfillment_status_valid",
        ),
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_orders_id_store_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True)

    order_number: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    request_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    source: Mapped[str] = mapped_column(
        String(40),
        default="web_checkout",
        nullable=False,
    )
    fulfillment_method: Mapped[str] = mapped_column(
        String(40),
        default="seller_confirmation",
        nullable=False,
    )
    whatsapp_handoff_status: Mapped[str] = mapped_column(
        String(30),
        default="not_requested",
        nullable=False,
    )
    whatsapp_handoff_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    handoff_metadata: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    payment_status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )
    fulfillment_status: Mapped[str] = mapped_column(
        String(40),
        default="not_started",
        server_default=text("'not_started'"),
        nullable=False,
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    payment_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    inventory_deducted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_oversold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(255))
    delivery_address: Mapped[str | None] = mapped_column(Text)
    customer_note: Mapped[str | None] = mapped_column(Text)

    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="GHS")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_order_items_order_store",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_order_items_product_store",
        ),
        ForeignKeyConstraint(
            ["variant_id", "product_id", "store_id"],
            [
                "product_variants.id",
                "product_variants.product_id",
                "product_variants.store_id",
            ],
            name="fk_order_items_variant_product_store",
        ),
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_order_items_id_store_id",
        ),
        UniqueConstraint(
            "id",
            "order_id",
            "store_id",
            name="uq_order_items_id_order_store",
        ),
        UniqueConstraint(
            "id",
            "variant_id",
            "store_id",
            name="uq_order_items_id_variant_store",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )

    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_type: Mapped[str] = mapped_column(
        String(50),
        default="physical",
        nullable=False,
    )
    selected_options: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
    )
    configuration_snapshot: Mapped[list] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    variant_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    required_customer_data: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    order = relationship("Order", back_populates="items")
