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


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_products_id_store_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(1000))


    product_type: Mapped[str] = mapped_column(String(50), default="physical", nullable=False)
    default_fulfillment_method: Mapped[str] = mapped_column(
        String(40),
        default="seller_confirmation",
        nullable=False,
    )
    allowed_fulfillment_methods: Mapped[list[str]] = mapped_column(
        JSONB,
        default=lambda: ["seller_confirmation"],
        nullable=False,
    )
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    stock_quantity: Mapped[int | None] = mapped_column(Integer)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


    store: Mapped["Store"] = relationship("Store", back_populates="products")
    order_fields = relationship(
        "ProductOrderField",
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductOrderField.sort_order, ProductOrderField.id",
        lazy="selectin",
    )
    variants = relationship(
        "ProductVariant",
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductVariant.created_at, ProductVariant.id",
        lazy="selectin",
    )


class ProductVariant(Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_product_variants_product_store",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["inventory_pool_id", "store_id"],
            ["inventory_pools.id", "inventory_pools.store_id"],
            name="fk_product_variants_inventory_pool_store",
        ),
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_product_variants_id_store_id",
        ),
        UniqueConstraint(
            "id",
            "product_id",
            "store_id",
            name="uq_product_variants_id_product_store",
        ),
        UniqueConstraint(
            "product_id",
            "name",
            name="uq_product_variants_product_id_name",
        ),
        CheckConstraint(
            "price > 0 AND price < 'Infinity'::numeric",
            name="ck_product_variants_price_positive_finite",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="ck_product_variants_currency_format",
        ),
        CheckConstraint(
            "fulfillment_mode IN ("
            "'INSTANT_CODE', 'INSTANT_PIN_PAIR', 'INSTANT_LINK', "
            "'SECURE_MANUAL_DELIVERY', 'MANUAL_INVITATION', "
            "'MANUAL_ACCOUNT_SETUP', 'SHARED_CAPACITY', "
            "'LIVE_ASSISTED_FULFILLMENT', "
            "'CUSTOMER_ACTION_REQUIRED', 'CUSTOM_MANUAL'"
            ")",
            name="ck_product_variants_fulfillment_mode_valid",
        ),
        CheckConstraint(
            "inventory_type IN ("
            "'NONE', 'UNIQUE', 'SHARED_CAPACITY', 'MANUAL'"
            ")",
            name="ck_product_variants_inventory_type_valid",
        ),
        CheckConstraint(
            "(inventory_type = 'UNIQUE' AND capacity IS NULL) OR "
            "(inventory_type = 'SHARED_CAPACITY' AND "
            "((inventory_pool_id IS NULL AND capacity IS NOT NULL) OR "
            "(inventory_pool_id IS NOT NULL AND capacity IS NULL))) OR "
            "(inventory_type IN ('NONE', 'MANUAL') AND "
            "inventory_pool_id IS NULL AND capacity IS NULL)",
            name="ck_product_variants_inventory_shape",
        ),
        CheckConstraint(
            "fulfillment_mode NOT IN "
            "('INSTANT_CODE', 'INSTANT_PIN_PAIR', 'INSTANT_LINK') OR "
            "inventory_type = 'UNIQUE'",
            name="ck_product_variants_instant_inventory",
        ),
        CheckConstraint(
            "fulfillment_mode <> 'SHARED_CAPACITY' OR "
            "inventory_type = 'SHARED_CAPACITY'",
            name="ck_product_variants_shared_mode_inventory",
        ),
        CheckConstraint(
            "capacity IS NULL OR capacity >= 0",
            name="ck_product_variants_capacity_non_negative",
        ),
        CheckConstraint(
            "capacity_reserved >= 0 AND capacity_allocated >= 0",
            name="ck_product_variants_capacity_counters_non_negative",
        ),
        CheckConstraint(
            "capacity IS NULL OR "
            "capacity_reserved + capacity_allocated <= capacity",
            name="ck_product_variants_capacity_not_oversold",
        ),
        CheckConstraint(
            "low_stock_threshold >= 0",
            name="ck_product_variants_low_stock_non_negative",
        ),
        CheckConstraint(
            "expected_delivery_minutes >= 0",
            name="ck_product_variants_delivery_time_non_negative",
        ),
        CheckConstraint(
            "notification_priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')",
            name="ck_product_variants_notification_priority_valid",
        ),
        Index(
            "ix_product_variants_store_product_active",
            "store_id",
            "product_id",
            "is_active",
            "is_available",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    inventory_pool_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        default="GHS",
        server_default=text("'GHS'"),
        nullable=False,
    )
    required_customer_field_keys: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    fulfillment_mode: Mapped[str] = mapped_column(String(50), nullable=False)
    inventory_type: Mapped[str] = mapped_column(
        String(30),
        default="NONE",
        server_default=text("'NONE'"),
        nullable=False,
    )
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capacity_reserved: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    capacity_allocated: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    seller_instructions: Mapped[str | None] = mapped_column(Text)
    customer_instructions: Mapped[str | None] = mapped_column(Text)
    expected_delivery_minutes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    notification_priority: Mapped[str] = mapped_column(
        String(20),
        default="NORMAL",
        server_default=text("'NORMAL'"),
        nullable=False,
    )
    is_available: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    low_stock_threshold: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    product = relationship("Product", back_populates="variants")
