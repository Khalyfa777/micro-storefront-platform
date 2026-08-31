import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import String, Boolean, Text, DateTime, ForeignKey, func, Numeric, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

class Store(Base):
    __tablename__ = "stores"

    __table_args__ = (
        CheckConstraint(
            (
                "storefront_template IN "
                "('legacy', 'compact', 'showcase', "
                "'grid', 'catalogue', 'editorial')"
            ),
            name="ck_stores_storefront_template",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    bio: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    banner_url: Mapped[str | None] = mapped_column(String(500))
    whatsapp_number: Mapped[str | None] = mapped_column(String(20))
    social_links: Mapped[dict] = mapped_column(JSONB, default=dict)
    category: Mapped[str | None] = mapped_column(String(255))
    theme: Mapped[str] = mapped_column(String(50), default="default")
    storefront_template: Mapped[str] = mapped_column(
        String(32),
        default="legacy",
        server_default="legacy",
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_status: Mapped[str] = mapped_column(
        String(20),
        default="draft",
        nullable=False,
    )
    plan_name: Mapped[str] = mapped_column(String(50), default="starter", nullable=False)
    subscription_status: Mapped[str] = mapped_column(String(30), default="trial", nullable=False)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subscription_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_payment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    monthly_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    owner = relationship("User", back_populates="stores")
    products = relationship("Product", back_populates="store", cascade="all, delete-orphan")

Index(
    "ix_stores_owner_created_at_id_desc",
    Store.owner_id,
    Store.created_at.desc(),
    Store.id.desc(),
)
