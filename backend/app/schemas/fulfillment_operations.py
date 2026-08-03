from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class FulfillmentQueueItem(BaseModel):
    job_id: UUID
    order_id: UUID
    order_number: str
    order_status: str
    payment_status: str
    fulfillment_status: str
    product_name: str
    customer_name: str
    customer_phone: str
    customer_email: str | None = None
    fulfillment_mode: str
    state: str
    workflow_step: str
    urgency: str
    action_required: str
    action_due_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CustomerFieldResponse(BaseModel):
    field_key: str
    label: str
    field_type: str
    is_required: bool
    is_sensitive: bool
    customer_visible: bool
    seller_visible: bool
    validation_rules: dict[str, object] = Field(default_factory=dict)
    has_value: bool
    submitted_at: datetime | None = None
    value: object | None = None


class CustomerInformationSubmission(BaseModel):
    job_id: UUID
    values: dict[str, object] = Field(min_length=1, max_length=50)

    @field_validator("values")
    @classmethod
    def normalize_keys(cls, values: dict[str, object]) -> dict[str, object]:
        normalized: dict[str, object] = {}
        for key, value in values.items():
            clean_key = str(key).strip().lower()
            if not clean_key or len(clean_key) > 50:
                raise ValueError("Customer information contains an invalid field key.")
            normalized[clean_key] = value
        return normalized


class CustomerInformationRequest(BaseModel):
    field_keys: list[str] = Field(min_length=1, max_length=50)
    message: str | None = Field(default=None, max_length=1000)


class CustomerFieldRevealResponse(BaseModel):
    field_key: str
    value: object
    revealed_at: datetime


class InventoryAssignmentRequest(BaseModel):
    inventory_item_id: UUID


class InternalAuditNoteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Audit note is required.")
        return normalized


class NotificationResponse(BaseModel):
    id: UUID
    order_id: UUID
    transaction_id: UUID
    payment_reference: str
    channel: str
    recipient: str
    template_key: str
    payload: dict[str, object]
    status: str
    attempt_count: int
    max_attempts: int
    next_attempt_at: datetime
    last_attempt_at: datetime | None
    delivered_at: datetime | None
    failure_reason: str | None
    dead_lettered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class NotificationDispatchRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)


class FulfillmentAlertResponse(BaseModel):
    alert_type: Literal[
        "low_inventory",
        "inventory_exhausted",
        "low_shared_capacity",
        "shared_capacity_exhausted",
        "job_nearing_expiry",
        "assisted_job_overdue",
        "notification_failure",
    ]
    severity: Literal["info", "warning", "critical"]
    title: str
    detail: str
    job_id: UUID | None = None
    variant_id: UUID | None = None
    order_id: UUID | None = None
    notification_id: UUID | None = None
    available_units: int | None = None
    threshold: int | None = None
    due_at: datetime | None = None


class PublicFulfillmentStatusItem(BaseModel):
    job_id: UUID
    mode: str
    state: str
    workflow_step: str
    customer_instructions: str | None
    delivery_available: bool
    expires_at: datetime | None
    customer_fields: list[CustomerFieldResponse] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)


class PublicFulfillmentStatusResponse(BaseModel):
    order_number: str
    payment_status: str
    fulfillment_status: str
    items: list[PublicFulfillmentStatusItem]
