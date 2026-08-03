from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AdminSellerOnboardingSettingsResponse(
    BaseModel
):
    id: Literal[1]
    free_trial_enabled: bool
    trial_days: int = Field(
        ge=1,
        le=365,
    )
    paid_subscription_days: int = Field(
        ge=1,
        le=365,
    )
    updated_at: datetime


class AdminSellerOnboardingSettingsUpdate(
    BaseModel
):
    expected_updated_at: datetime
    free_trial_enabled: bool
    trial_days: int = Field(
        ge=1,
        le=365,
    )
