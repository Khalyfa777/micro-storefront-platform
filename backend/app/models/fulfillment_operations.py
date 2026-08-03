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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FulfillmentCustomerField(Base):
    __tablename__ = "fulfillment_customer_fields"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "order_id", "order_item_id", "store_id"],
            [
                "fulfillment_jobs.id",
                "fulfillment_jobs.order_id",
                "fulfillment_jobs.order_item_id",
                "fulfillment_jobs.store_id",
            ],
            name="fk_fulfillment_customer_fields_job_order_item_store",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "job_id",
            "field_key",
            name="uq_fulfillment_customer_fields_job_key",
        ),
        CheckConstraint(
            "field_key ~ '^[a-z][a-z0-9_]{0,49}$'",
            name="ck_fulfillment_customer_fields_key_format",
        ),
        CheckConstraint(
            "field_type IN ('text', 'textarea', 'select', 'radio', "
            "'checkbox', 'number', 'date', 'time', 'datetime', 'phone', 'email')",
            name="ck_fulfillment_customer_fields_type_valid",
        ),
        CheckConstraint(
            "submitted_by_type IS NULL OR submitted_by_type IN "
            "('system', 'seller', 'customer')",
            name="ck_fulfillment_customer_fields_actor_type_valid",
        ),
        CheckConstraint(
            "encryption_key_version IS NULL OR encryption_key_version > 0",
            name="ck_fulfillment_customer_fields_key_version_positive",
        ),
        CheckConstraint(
            "(has_value = false AND encrypted_value IS NULL) OR "
            "(has_value = true AND encrypted_value IS NOT NULL "
            "AND encryption_key_version IS NOT NULL)",
            name="ck_fulfillment_customer_fields_value_shape",
        ),
        Index(
            "ix_fulfillment_customer_fields_store_job",
            "store_id",
            "job_id",
            "field_key",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    field_key: Mapped[str] = mapped_column(String(50), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    field_type: Mapped[str] = mapped_column(String(30), nullable=False)
    is_required: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    is_sensitive: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    customer_visible: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    seller_visible: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    validation_rules: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    encrypted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    encryption_key_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_value: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    submitted_by_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class FulfillmentInternalNote(Base):
    __tablename__ = "fulfillment_internal_notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "order_id", "order_item_id", "store_id"],
            [
                "fulfillment_jobs.id",
                "fulfillment_jobs.order_id",
                "fulfillment_jobs.order_item_id",
                "fulfillment_jobs.store_id",
            ],
            name="fk_fulfillment_internal_notes_job_order_item_store",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "encryption_key_version > 0",
            name="ck_fulfillment_internal_notes_key_version_positive",
        ),
        Index(
            "ix_fulfillment_internal_notes_store_job",
            "store_id",
            "job_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    encrypted_note: Mapped[str] = mapped_column(Text, nullable=False)
    encryption_key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )



class FulfillmentDeliveryToken(Base):
    __tablename__ = "fulfillment_delivery_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_fulfillment_delivery_tokens_order_store",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "token_hash",
            name="uq_fulfillment_delivery_tokens_token_hash",
        ),
        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_fulfillment_delivery_tokens_hash_format",
        ),
        CheckConstraint(
            "use_count >= 0",
            name="ck_fulfillment_delivery_tokens_use_count_non_negative",
        ),
        Index(
            "ix_fulfillment_delivery_tokens_order",
            "store_id",
            "order_id",
            "created_at",
        ),
        Index(
            "ix_fulfillment_delivery_tokens_active",
            "token_hash",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    use_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_notification_outbox_order_store",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "store_id",
            "event_key",
            "channel",
            "recipient",
            name="uq_notification_outbox_event_channel_recipient",
        ),
        CheckConstraint(
            "channel IN ('dashboard', 'email')",
            name="ck_notification_outbox_channel_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'delivered', 'retry', "
            "'dead_letter', 'cancelled')",
            name="ck_notification_outbox_status_valid",
        ),
        CheckConstraint(
            "attempt_count >= 0 AND max_attempts > 0",
            name="ck_notification_outbox_attempts_valid",
        ),
        Index(
            "ix_notification_outbox_due",
            "status",
            "next_attempt_at",
            "created_at",
            "id",
        ),
        Index(
            "ix_notification_outbox_store_created",
            "store_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payment_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    template_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default=text("'pending'"), nullable=False
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, default=5, server_default=text("5"), nullable=False
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    dead_lettered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
