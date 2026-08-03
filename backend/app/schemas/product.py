
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.product_order_field import (
    ProductOrderFieldCreate,
    ProductOrderFieldResponse,
)
from app.services.conversational_ordering import (
    normalize_fulfillment_configuration,
    validate_order_field_definitions,
)


ProductType = Literal[
    "physical",
    "digital",
    "subscription",
    "service",
    "food",
    "booking",
    "custom",
]

FulfillmentMethod = Literal[
    "delivery",
    "pickup",
    "digital_delivery",
    "activation",
    "appointment",
    "on_site_service",
    "remote_service",
    "reservation",
    "seller_confirmation",
]

FulfillmentMode = Literal[
    "INSTANT_CODE",
    "INSTANT_PIN_PAIR",
    "INSTANT_LINK",
    "SECURE_MANUAL_DELIVERY",
    "MANUAL_INVITATION",
    "MANUAL_ACCOUNT_SETUP",
    "SHARED_CAPACITY",
    "LIVE_ASSISTED_FULFILLMENT",
    "CUSTOMER_ACTION_REQUIRED",
    "CUSTOM_MANUAL",
]

InventoryType = Literal[
    "NONE",
    "UNIQUE",
    "SHARED_CAPACITY",
    "MANUAL",
]

NotificationPriority = Literal["LOW", "NORMAL", "HIGH", "URGENT"]


class ProductVariantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    price: Decimal = Field(gt=0)
    currency: str = Field(default="GHS", pattern=r"^[A-Z]{3}$")
    required_customer_field_keys: list[str] = Field(
        default_factory=list,
        max_length=50,
    )
    fulfillment_mode: FulfillmentMode
    inventory_type: InventoryType = "NONE"
    inventory_pool_id: UUID | None = None
    capacity: int | None = Field(default=None, ge=0)
    seller_instructions: str | None = Field(default=None, max_length=4000)
    customer_instructions: str | None = Field(default=None, max_length=4000)
    expected_delivery_minutes: int = Field(default=0, ge=0, le=525600)
    notification_priority: NotificationPriority = "NORMAL"
    is_available: bool = True
    is_active: bool = True
    low_stock_threshold: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_inventory_shape(self):
        normalized_name = self.name.strip()
        if not normalized_name:
            raise ValueError("Variant name is required.")
        self.name = normalized_name

        keys = [key.strip().lower() for key in self.required_customer_field_keys]
        if len(keys) != len(set(keys)):
            raise ValueError("Required customer field keys must be unique.")
        self.required_customer_field_keys = keys

        if self.inventory_type == "UNIQUE":
            if self.capacity is not None:
                raise ValueError("Unique inventory capacity is counted from items.")
        elif self.inventory_type == "SHARED_CAPACITY":
            if self.inventory_pool_id is None and self.capacity is None:
                raise ValueError(
                    "Shared-capacity variants require a pool or local capacity."
                )
            if self.inventory_pool_id is not None and self.capacity is not None:
                raise ValueError(
                    "Shared capacity must come from either a pool or the variant."
                )
        elif self.inventory_pool_id is not None:
            raise ValueError(
                "An inventory pool is supported only for unique or shared capacity."
            )
        elif self.capacity is not None:
            raise ValueError("Capacity is supported only for shared-capacity inventory.")

        instant_modes = {
            "INSTANT_CODE",
            "INSTANT_PIN_PAIR",
            "INSTANT_LINK",
        }
        if self.fulfillment_mode in instant_modes and self.inventory_type != "UNIQUE":
            raise ValueError("Instant delivery modes require unique inventory.")
        if (
            self.fulfillment_mode == "SHARED_CAPACITY"
            and self.inventory_type != "SHARED_CAPACITY"
        ):
            raise ValueError("SHARED_CAPACITY mode requires shared-capacity inventory.")
        return self


class ProductVariantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    price: Decimal | None = Field(default=None, gt=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    required_customer_field_keys: list[str] | None = Field(default=None, max_length=50)
    fulfillment_mode: FulfillmentMode | None = None
    inventory_type: InventoryType | None = None
    inventory_pool_id: UUID | None = None
    capacity: int | None = Field(default=None, ge=0)
    seller_instructions: str | None = Field(default=None, max_length=4000)
    customer_instructions: str | None = Field(default=None, max_length=4000)
    expected_delivery_minutes: int | None = Field(default=None, ge=0, le=525600)
    notification_priority: NotificationPriority | None = None
    is_available: bool | None = None
    is_active: bool | None = None
    low_stock_threshold: int | None = Field(default=None, ge=0)


class ProductVariantResponse(BaseModel):
    id: UUID
    store_id: UUID
    product_id: UUID
    inventory_pool_id: UUID | None
    name: str
    price: Decimal
    currency: str
    required_customer_field_keys: list[str] = Field(default_factory=list)
    fulfillment_mode: str
    inventory_type: str
    capacity: int | None
    capacity_reserved: int
    capacity_allocated: int
    seller_instructions: str | None
    customer_instructions: str | None
    expected_delivery_minutes: int
    notification_priority: str
    is_available: bool
    is_active: bool
    low_stock_threshold: int
    model_config = ConfigDict(from_attributes=True)


class ProductCreate(BaseModel):
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    product_type: ProductType = "physical"
    default_fulfillment_method: FulfillmentMethod | None = None
    allowed_fulfillment_methods: list[FulfillmentMethod] | None = None
    price: Decimal = Field(gt=0)
    stock_quantity: int | None = Field(default=0, ge=0)
    is_active: bool = True
    is_featured: bool = False
    order_fields: list[ProductOrderFieldCreate] = Field(
        default_factory=list,
        max_length=50,
    )

    @model_validator(mode="after")
    def normalize_fulfillment(self):
        default_method, allowed_methods = normalize_fulfillment_configuration(
            self.product_type,
            self.default_fulfillment_method,
            self.allowed_fulfillment_methods,
        )
        self.default_fulfillment_method = default_method
        self.allowed_fulfillment_methods = allowed_methods
        validate_order_field_definitions(
            field.model_dump() for field in self.order_fields
        )
        return self


class ProductUpdate(BaseModel):
    name: str | None = None
    slug: str | None = None
    description: str | None = None
    image_url: str | None = None
    product_type: ProductType | None = None
    default_fulfillment_method: FulfillmentMethod | None = None
    allowed_fulfillment_methods: list[FulfillmentMethod] | None = None
    price: Decimal | None = Field(default=None, gt=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    is_active: bool | None = None
    is_featured: bool | None = None
    order_fields: list[ProductOrderFieldCreate] | None = Field(
        default=None,
        max_length=50,
    )

    @model_validator(mode="after")
    def validate_order_fields(self):
        if self.order_fields is not None:
            validate_order_field_definitions(
                field.model_dump() for field in self.order_fields
            )
        return self


class ProductResponse(BaseModel):
    id: UUID
    store_id: UUID
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    product_type: str
    default_fulfillment_method: str = "seller_confirmation"
    allowed_fulfillment_methods: list[str] = Field(
        default_factory=lambda: ["seller_confirmation"]
    )
    price: Decimal = Field(gt=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    is_active: bool
    is_featured: bool
    order_fields: list[ProductOrderFieldResponse] = Field(default_factory=list)
    variants: list[ProductVariantResponse] = Field(default_factory=list)
    model_config = ConfigDict(from_attributes=True)


class PublicProductVariantResponse(BaseModel):
    id: UUID
    product_id: UUID
    name: str
    price: Decimal
    currency: str
    required_customer_field_keys: list[str] = Field(default_factory=list)
    fulfillment_mode: str
    customer_instructions: str | None
    expected_delivery_minutes: int
    is_available: bool
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class PublicProductResponse(BaseModel):
    id: UUID
    store_id: UUID
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    product_type: str
    default_fulfillment_method: str = "seller_confirmation"
    allowed_fulfillment_methods: list[str] = Field(
        default_factory=lambda: ["seller_confirmation"]
    )
    price: Decimal = Field(gt=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    is_active: bool
    is_featured: bool
    order_fields: list[ProductOrderFieldResponse] = Field(default_factory=list)
    variants: list[PublicProductVariantResponse] = Field(default_factory=list)
    model_config = ConfigDict(from_attributes=True)
