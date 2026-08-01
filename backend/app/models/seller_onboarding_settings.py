import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SellerOnboardingSettings(Base):
    __tablename__ = "seller_onboarding_settings"

    __table_args__ = (
        CheckConstraint(
            "id = 1",
            name=(
                "ck_seller_onboarding_settings_"
                "singleton_id"
            ),
        ),
        CheckConstraint(
            "trial_days BETWEEN 1 AND 365",
            name=(
                "ck_seller_onboarding_settings_"
                "trial_days"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        default=1,
        server_default=text("1"),
    )
    free_trial_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    trial_days: Mapped[int] = mapped_column(
        Integer,
        default=14,
        server_default=text("14"),
        nullable=False,
    )
    updated_by_user_id: Mapped[
        uuid.UUID | None
    ] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            name=(
                "fk_seller_onboarding_settings_"
                "updated_by_user_id_users"
            ),
            ondelete="SET NULL",
        ),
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


class SellerOnboardingSettingsEvent(Base):
    __tablename__ = (
        "seller_onboarding_settings_events"
    )

    __table_args__ = (
        CheckConstraint(
            (
                "actor_role IN "
                "('admin', 'platform_admin', 'super_admin')"
            ),
            name=(
                "ck_seller_onboarding_settings_events_"
                "actor_role"
            ),
        ),
        CheckConstraint(
            "previous_trial_days BETWEEN 1 AND 365",
            name=(
                "ck_seller_onboarding_settings_events_"
                "previous_trial_days"
            ),
        ),
        CheckConstraint(
            "new_trial_days BETWEEN 1 AND 365",
            name=(
                "ck_seller_onboarding_settings_events_"
                "new_trial_days"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    settings_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "seller_onboarding_settings.id",
            name=(
                "fk_seller_onboarding_settings_events_"
                "settings_id_settings"
            ),
            ondelete="RESTRICT",
        ),
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    actor_user_id: Mapped[
        uuid.UUID | None
    ] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            name=(
                "fk_seller_onboarding_settings_events_"
                "actor_user_id_users"
            ),
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    actor_role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    previous_free_trial_enabled: Mapped[
        bool
    ] = mapped_column(
        Boolean,
        nullable=False,
    )
    new_free_trial_enabled: Mapped[
        bool
    ] = mapped_column(
        Boolean,
        nullable=False,
    )
    previous_trial_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    new_trial_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


Index(
    (
        "ix_seller_onboarding_settings_events_"
        "created_at_id"
    ),
    SellerOnboardingSettingsEvent.created_at,
    SellerOnboardingSettingsEvent.id,
)
