import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Transaction(Base):
    __tablename__ = "transactions"

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_transactions_order_store",
        ),
        Index(
            "uq_transactions_provider_transaction_id",
            "provider",
            "provider_transaction_id",
            unique=True,
            postgresql_where=text(
                "provider_transaction_id IS NOT NULL"
            ),
        ),
        Index(
            "uq_transactions_active_order_provider",
            "order_id",
            "provider",
            unique=True,
            postgresql_where=text(
                "status IN ('pending', 'success')"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True)

    provider: Mapped[str] = mapped_column(String(30), default="paystack", nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    provider_transaction_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    payer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="GHS", nullable=False)

    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    authorization_url: Mapped[str | None] = mapped_column(String(1000))
    access_code: Mapped[str | None] = mapped_column(String(255))

    raw_response: Mapped[dict | None] = mapped_column(JSON)
    confirmation_source: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )
    failure_code: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
