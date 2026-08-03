from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


InventoryPoolType = Literal["UNIQUE", "SHARED_CAPACITY"]
InventoryPayloadKind = Literal["CODE", "PIN_PAIR", "LINK", "GENERIC"]


class InventoryPoolCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    pool_type: InventoryPoolType
    capacity_total: int | None = Field(default=None, ge=0)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_capacity(self):
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Pool name is required.")
        if self.pool_type == "UNIQUE" and self.capacity_total is not None:
            raise ValueError("Unique pool capacity is counted from inventory items.")
        if self.pool_type == "SHARED_CAPACITY" and self.capacity_total is None:
            raise ValueError("Shared-capacity pools require total capacity.")
        return self


class InventoryPoolUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    capacity_total: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class InventoryPoolResponse(BaseModel):
    id: UUID
    store_id: UUID
    name: str
    pool_type: str
    capacity_total: int | None
    capacity_reserved: int
    capacity_allocated: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class InventoryPayload(BaseModel):
    payload_kind: InventoryPayloadKind
    payload: dict[str, str] = Field(min_length=1, max_length=10)
    expires_at: datetime | None = None


class InventoryImportRequest(BaseModel):
    variant_id: UUID | None = None
    inventory_pool_id: UUID | None = None
    items: list[InventoryPayload] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_target(self):
        if (self.variant_id is None) == (self.inventory_pool_id is None):
            raise ValueError("Specify exactly one variant or unique inventory pool.")
        return self


class InventoryImportResponse(BaseModel):
    imported_count: int
    duplicate_count: int


class FulfillmentEventResponse(BaseModel):
    id: UUID
    actor_type: str
    actor_id: UUID | None
    event_type: str
    from_state: str | None
    to_state: str | None
    metadata: dict[str, object] = Field(default_factory=dict)
    created_at: datetime


class FulfillmentJobResponse(BaseModel):
    id: UUID
    store_id: UUID
    order_id: UUID
    order_item_id: UUID
    variant_id: UUID
    inventory_pool_id: UUID | None
    fulfillment_mode: str
    state: str
    workflow_step: str
    payment_confirmed: bool
    quantity: int
    required_customer_data: dict[str, object] = Field(default_factory=dict)
    variant_snapshot: dict[str, object] = Field(default_factory=dict)
    customer_instructions: str | None
    seller_instructions: str | None
    expected_delivery_minutes: int
    notification_priority: str
    capacity_source: str
    capacity_units: int
    delivery_available: bool
    delivery_token_expires_at: datetime | None
    first_revealed_at: datetime | None
    completed_at: datetime | None
    action_due_at: datetime | None = None
    expires_at: datetime | None = None
    delivery_payload_expires_at: datetime | None = None
    failure_reason: str | None = None
    internal_note_count: int = 0
    created_at: datetime
    updated_at: datetime
    events: list[FulfillmentEventResponse] = Field(default_factory=list)


class SellerFulfillmentAction(BaseModel):
    action: Literal[
        "provide_delivery",
        "provide_account_identifier",
        "provide_phone_number",
        "provide_temporary_code",
        "mark_invitation_sent",
        "record_account_setup",
        "request_customer_information",
        "advance",
        "complete",
        "fail",
        "cancel",
        "revoke_delivery",
    ]
    delivery_payload: dict[str, str] | None = Field(default=None, max_length=10)
    note: str | None = Field(default=None, max_length=1000)


class DeliveryClaimRequest(BaseModel):
    order_number: str = Field(min_length=3, max_length=30)
    customer_phone: str = Field(min_length=7, max_length=30)


class DeliveryClaimResponse(BaseModel):
    delivery_token: str
    expires_at: datetime
    job_count: int


class CustomerFulfillmentAction(BaseModel):
    action: Literal[
        "request_sign_in_code",
        "request_verification_code",
        "submit_verification_code",
        "acknowledge",
    ]
    response_value: str | None = Field(default=None, min_length=1, max_length=500)


class DeliveryItemResponse(BaseModel):
    job_id: UUID
    mode: str
    state: str
    workflow_step: str
    customer_instructions: str | None
    delivery_payload: dict[str, object] | None = None
    revealed_at: datetime | None = None


class DeliveryResponse(BaseModel):
    order_number: str
    items: list[DeliveryItemResponse]
