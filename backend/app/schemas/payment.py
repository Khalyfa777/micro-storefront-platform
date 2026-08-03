from uuid import UUID
from decimal import Decimal

from pydantic import BaseModel, EmailStr


class PaymentInitializeRequest(BaseModel):
    order_id: UUID
    customer_email: EmailStr | None = None


class PaymentInitializeResponse(BaseModel):
    authorization_url: str
    access_code: str
    reference: str


class PaymentVerificationResponse(BaseModel):
    status: str
    message: str
    order_id: UUID
    order_number: str
    store_slug: str
    payment_status: str
    fulfillment_status: str
    order_status: str
    inventory_deducted: bool
    amount: Decimal
    currency: str
    already_confirmed: bool = False
