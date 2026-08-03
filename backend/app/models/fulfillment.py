import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class InventoryPool(Base):
    __tablename__ = "inventory_pools"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_inventory_pools_id_store_id",
        ),
        UniqueConstraint(
            "store_id",
            "name",
            name="uq_inventory_pools_store_id_name",
        ),
        CheckConstraint(
            "pool_type IN ('UNIQUE', 'SHARED_CAPACITY')",
            name="ck_inventory_pools_type_valid",
        ),
        CheckConstraint(
            "(pool_type = 'UNIQUE' AND capacity_total IS NULL) OR "
            "(pool_type = 'SHARED_CAPACITY' AND capacity_total IS NOT NULL)",
            name="ck_inventory_pools_capacity_shape",
        ),
        CheckConstraint(
            "capacity_total IS NULL OR capacity_total >= 0",
            name="ck_inventory_pools_capacity_non_negative",
        ),
        CheckConstraint(
            "capacity_reserved >= 0 AND capacity_allocated >= 0",
            name="ck_inventory_pools_counters_non_negative",
        ),
        CheckConstraint(
            "capacity_total IS NULL OR "
            "capacity_reserved + capacity_allocated <= capacity_total",
            name="ck_inventory_pools_capacity_not_oversold",
        ),
        Index(
            "ix_inventory_pools_store_active",
            "store_id",
            "is_active",
            "pool_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    pool_type: Mapped[str] = mapped_column(String(30), nullable=False)
    capacity_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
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
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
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

    inventory_items = relationship(
        "FulfillmentInventoryItem",
        back_populates="inventory_pool",
        lazy="selectin",
    )


class FulfillmentInventoryItem(Base):
    __tablename__ = "fulfillment_inventory_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["variant_id", "store_id"],
            ["product_variants.id", "product_variants.store_id"],
            name="fk_fulfillment_inventory_variant_store",
        ),
        ForeignKeyConstraint(
            ["inventory_pool_id", "store_id"],
            ["inventory_pools.id", "inventory_pools.store_id"],
            name="fk_fulfillment_inventory_pool_store",
        ),
        ForeignKeyConstraint(
            ["assigned_order_item_id", "store_id"],
            ["order_items.id", "order_items.store_id"],
            name="fk_fulfillment_inventory_order_item_store",
        ),
        UniqueConstraint(
            "store_id",
            "payload_fingerprint",
            name="uq_fulfillment_inventory_store_fingerprint",
        ),
        CheckConstraint(
            "payload_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_fulfillment_inventory_fingerprint_format",
        ),
        CheckConstraint(
            "payload_kind IN ('CODE', 'PIN_PAIR', 'LINK', 'GENERIC')",
            name="ck_fulfillment_inventory_payload_kind_valid",
        ),
        CheckConstraint(
            "state IN ("
            "'available', 'reserved', 'delivered', 'disabled', 'expired'"
            ")",
            name="ck_fulfillment_inventory_state_valid",
        ),
        CheckConstraint(
            "(state = 'available' AND assigned_order_item_id IS NULL) OR "
            "(state IN ('reserved', 'delivered') "
            "AND assigned_order_item_id IS NOT NULL) OR "
            "state IN ('disabled', 'expired')",
            name="ck_fulfillment_inventory_assignment_state",
        ),
        CheckConstraint(
            "encryption_key_version > 0",
            name="ck_fulfillment_inventory_key_version_positive",
        ),
        CheckConstraint(
            "(variant_id IS NULL) <> (inventory_pool_id IS NULL)",
            name="ck_fulfillment_inventory_exactly_one_target",
        ),
        Index(
            "ix_fulfillment_inventory_variant_available",
            "store_id",
            "variant_id",
            "state",
            "created_at",
            "id",
        ),
        Index(
            "ix_fulfillment_inventory_pool_available",
            "store_id",
            "inventory_pool_id",
            "state",
            "created_at",
            "id",
        ),
        Index(
            "ix_fulfillment_inventory_assignment",
            "store_id",
            "assigned_order_item_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    inventory_pool_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    payload_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    encrypted_payload: Mapped[str] = mapped_column(Text, nullable=False)
    payload_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    encryption_key_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    state: Mapped[str] = mapped_column(
        String(20),
        default="available",
        server_default=text("'available'"),
        nullable=False,
    )
    assigned_order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    reserved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reserved_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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

    inventory_pool = relationship(
        "InventoryPool",
        back_populates="inventory_items",
    )


class FulfillmentJob(Base):
    __tablename__ = "fulfillment_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_fulfillment_jobs_order_store",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "order_id", "store_id"],
            ["order_items.id", "order_items.order_id", "order_items.store_id"],
            name="fk_fulfillment_jobs_order_item_order_store",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "variant_id", "store_id"],
            ["order_items.id", "order_items.variant_id", "order_items.store_id"],
            name="fk_fulfillment_jobs_order_item_variant_store",
        ),
        ForeignKeyConstraint(
            ["variant_id", "store_id"],
            ["product_variants.id", "product_variants.store_id"],
            name="fk_fulfillment_jobs_variant_store",
        ),
        ForeignKeyConstraint(
            ["inventory_pool_id", "store_id"],
            ["inventory_pools.id", "inventory_pools.store_id"],
            name="fk_fulfillment_jobs_pool_store",
        ),
        UniqueConstraint(
            "id",
            "store_id",
            name="uq_fulfillment_jobs_id_store_id",
        ),
        UniqueConstraint(
            "id",
            "order_id",
            "order_item_id",
            "store_id",
            name="uq_fulfillment_jobs_id_order_item_store",
        ),
        UniqueConstraint(
            "order_item_id",
            name="uq_fulfillment_jobs_order_item_id",
        ),
        CheckConstraint(
            "fulfillment_mode IN ("
            "'INSTANT_CODE', 'INSTANT_PIN_PAIR', 'INSTANT_LINK', "
            "'SECURE_MANUAL_DELIVERY', 'MANUAL_INVITATION', "
            "'MANUAL_ACCOUNT_SETUP', 'SHARED_CAPACITY', "
            "'LIVE_ASSISTED_FULFILLMENT', "
            "'CUSTOMER_ACTION_REQUIRED', 'CUSTOM_MANUAL'"
            ")",
            name="ck_fulfillment_jobs_mode_valid",
        ),
        CheckConstraint(
            "state IN ("
            "'pending', 'awaiting_inventory', 'awaiting_seller', "
            "'awaiting_customer', 'processing', 'prepared', "
            "'delivered', 'completed', 'failed', 'cancelled', 'expired'"
            ")",
            name="ck_fulfillment_jobs_state_valid",
        ),
        CheckConstraint(
            "capacity_source IN ('NONE', 'POOL', 'VARIANT')",
            name="ck_fulfillment_jobs_capacity_source_valid",
        ),
        CheckConstraint(
            "capacity_units >= 0",
            name="ck_fulfillment_jobs_capacity_units_non_negative",
        ),
        CheckConstraint(
            "(capacity_source = 'NONE' AND capacity_units = 0) OR "
            "(capacity_source = 'POOL' AND capacity_units > 0 "
            "AND inventory_pool_id IS NOT NULL) OR "
            "(capacity_source = 'VARIANT' AND capacity_units > 0)",
            name="ck_fulfillment_jobs_capacity_binding",
        ),
        CheckConstraint(
            "quantity > 0",
            name="ck_fulfillment_jobs_quantity_positive",
        ),
        CheckConstraint(
            "expected_delivery_minutes >= 0",
            name="ck_fulfillment_jobs_delivery_time_non_negative",
        ),
        CheckConstraint(
            "internal_note_count >= 0",
            name="ck_fulfillment_jobs_internal_note_count_non_negative",
        ),
        CheckConstraint(
            "notification_priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')",
            name="ck_fulfillment_jobs_notification_priority_valid",
        ),
        CheckConstraint(
            "encryption_key_version IS NULL OR encryption_key_version > 0",
            name="ck_fulfillment_jobs_key_version_positive",
        ),
        CheckConstraint(
            "delivery_token_hash IS NULL OR "
            "delivery_token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_fulfillment_jobs_delivery_token_hash_format",
        ),
        Index(
            "ix_fulfillment_jobs_delivery_token_hash",
            "delivery_token_hash",
            postgresql_where=text("delivery_token_hash IS NOT NULL"),
        ),
        Index(
            "ix_fulfillment_jobs_store_state_created",
            "store_id",
            "state",
            "created_at",
            "id",
        ),
        Index(
            "ix_fulfillment_jobs_order",
            "store_id",
            "order_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    inventory_pool_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    fulfillment_mode: Mapped[str] = mapped_column(String(50), nullable=False)
    state: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )
    workflow_step: Mapped[str] = mapped_column(
        String(80),
        default="awaiting_payment",
        server_default=text("'awaiting_payment'"),
        nullable=False,
    )
    payment_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    required_customer_data: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    variant_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    customer_instructions: Mapped[str | None] = mapped_column(Text)
    seller_instructions: Mapped[str | None] = mapped_column(Text)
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
    capacity_source: Mapped[str] = mapped_column(
        String(20),
        default="NONE",
        server_default=text("'NONE'"),
        nullable=False,
    )
    capacity_units: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    encrypted_delivery_payload: Mapped[str | None] = mapped_column(Text)
    encryption_key_version: Mapped[int | None] = mapped_column(Integer)
    delivery_token_hash: Mapped[str | None] = mapped_column(String(64))
    delivery_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    delivery_token_revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    action_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    delivery_payload_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    internal_note_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    first_revealed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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

    events = relationship(
        "FulfillmentEvent",
        back_populates="job",
        order_by="FulfillmentEvent.created_at, FulfillmentEvent.id",
        lazy="selectin",
    )


class FulfillmentEvent(Base):
    __tablename__ = "fulfillment_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "order_id", "order_item_id", "store_id"],
            [
                "fulfillment_jobs.id",
                "fulfillment_jobs.order_id",
                "fulfillment_jobs.order_item_id",
                "fulfillment_jobs.store_id",
            ],
            name="fk_fulfillment_events_job_order_item_store",
        ),
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_fulfillment_events_order_store",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "store_id"],
            ["order_items.id", "order_items.store_id"],
            name="fk_fulfillment_events_order_item_store",
        ),
        CheckConstraint(
            "actor_type IN ('system', 'seller', 'customer')",
            name="ck_fulfillment_events_actor_type_valid",
        ),
        Index(
            "ix_fulfillment_events_job_created",
            "job_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_fulfillment_events_store_created",
            "store_id",
            "created_at",
            "id",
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
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(30))
    to_state: Mapped[str | None] = mapped_column(String(30))
    event_metadata: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    job = relationship("FulfillmentJob", back_populates="events")
