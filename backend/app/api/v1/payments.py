import json
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models import Order, Store, Transaction
from app.schemas.payment import (
    PaymentInitializeRequest,
    PaymentInitializeResponse,
    PaymentVerificationResponse,
)
from app.services.payment_capabilities import (
    ensure_store_can_use_tg_paystack,
)
from app.services.payment_confirmation import (
    PAYSTACK_PROVIDER,
    PaymentConfirmationError,
    PaymentConfirmationResult,
    amount_to_minor_units,
    confirm_payment,
    require_authorized_payment_reference,
)
from app.services.paystack import (
    PaystackServiceError,
    get_paystack_secret_key as load_paystack_secret_key,
    initialize_paystack_transaction,
    is_safe_paystack_checkout_url,
    validate_paystack_reference,
    verify_paystack_signature,
    verify_paystack_transaction,
)


router = APIRouter(prefix="/payments", tags=["payments"])

PAYMENT_EMAIL_REQUIRED_DETAIL = (
    "Enter a valid email address to continue with online payment."
)
PAYMENT_LINK_UNSAFE_DETAIL = (
    "This payment link cannot be safely reused. Start a new order to continue."
)
PAYMENT_LINK_EMAIL_MISMATCH_DETAIL = (
    "This order already has a payment link for a different email address."
)
PAYMENT_SETUP_IN_PROGRESS_DETAIL = (
    "Payment setup is already in progress. Please try again shortly."
)
_PAYMENT_EMAIL_ADAPTER = TypeAdapter(EmailStr)


def normalize_payment_email(
    value: object | None,
) -> str | None:
    if value is None:
        return None

    candidate = str(value).strip()

    if not candidate:
        return None

    try:
        validated = _PAYMENT_EMAIL_ADAPTER.validate_python(
            candidate
        )
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail=PAYMENT_EMAIL_REQUIRED_DETAIL,
        ) from error

    return str(validated).strip().lower()


def generate_reference() -> str:
    return f"MSF-{uuid4().hex[:16].upper()}"


def _raise_paystack_error(error: PaystackServiceError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail=error.message,
    ) from error


def _raise_confirmation_error(
    error: PaymentConfirmationError,
) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail=error.message,
    ) from error


def get_paystack_secret_key() -> str:
    try:
        return load_paystack_secret_key()
    except PaystackServiceError as error:
        _raise_paystack_error(error)


def _validate_reusable_transaction(
    *,
    transaction: Transaction,
    order: Order,
    email: str,
) -> None:
    try:
        normalized_reference = validate_paystack_reference(
            transaction.provider_reference
        )
    except PaystackServiceError as error:
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_LINK_UNSAFE_DETAIL,
        ) from error

    evidence = getattr(
        transaction,
        "raw_response",
        None,
    )

    if not (
        transaction.provider == PAYSTACK_PROVIDER
        and transaction.order_id == order.id
        and transaction.store_id == order.store_id
        and Decimal(transaction.amount) == Decimal(order.total)
        and str(transaction.currency).strip().upper()
        == str(order.currency).strip().upper()
        and isinstance(evidence, dict)
        and evidence.get("provider") == PAYSTACK_PROVIDER
        and evidence.get("operation") == "initialize"
        and evidence.get("reference")
        == normalized_reference
    ):
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_LINK_UNSAFE_DETAIL,
        )

    transaction_email = normalize_payment_email(
        transaction.payer_email
    )

    if not transaction_email:
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_LINK_UNSAFE_DETAIL,
        )

    if transaction_email != email:
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_LINK_EMAIL_MISMATCH_DETAIL,
        )

    if (
        not transaction.authorization_url
        or not transaction.access_code
        or not is_safe_paystack_checkout_url(
            transaction.authorization_url
        )
    ):
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_SETUP_IN_PROGRESS_DETAIL,
        )


@router.post(
    "/initialize",
    response_model=PaymentInitializeResponse,
)
async def initialize_payment(
    payload: PaymentInitializeRequest,
    db: AsyncSession = Depends(get_db),
):
    paystack_secret_key = get_paystack_secret_key()

    result = await db.execute(
        select(Order)
        .where(Order.id == payload.order_id)
        .with_for_update()
    )
    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    store_result = await db.execute(
        select(Store).where(Store.id == order.store_id)
    )
    store = store_result.scalar_one_or_none()

    if store is None:
        raise HTTPException(
            status_code=404,
            detail="Store not found",
        )

    await ensure_store_can_use_tg_paystack(db, store)

    if (
        order.status != "pending"
        or order.payment_status
        not in {"pending", "failed"}
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot initialize payment for an order "
                "that is no longer awaiting payment."
            ),
        )

    payload_email = normalize_payment_email(
        payload.customer_email
    )
    order_email = normalize_payment_email(
        order.customer_email
    )

    if (
        payload_email
        and order_email
        and payload_email != order_email
    ):
        raise HTTPException(
            status_code=409,
            detail=PAYMENT_LINK_EMAIL_MISMATCH_DETAIL,
        )

    email = order_email or payload_email

    if not email:
        raise HTTPException(
            status_code=422,
            detail=PAYMENT_EMAIL_REQUIRED_DETAIL,
        )

    existing_result = await db.execute(
        select(Transaction).where(
            Transaction.order_id == order.id,
            Transaction.provider == PAYSTACK_PROVIDER,
            Transaction.status.in_({"pending", "success"}),
        )
    )
    existing_transaction = (
        existing_result.scalar_one_or_none()
    )

    if existing_transaction is not None:
        if existing_transaction.status == "success":
            raise HTTPException(
                status_code=409,
                detail="This order has already been paid.",
            )

        _validate_reusable_transaction(
            transaction=existing_transaction,
            order=order,
            email=email,
        )

        if order.customer_email != email:
            order.customer_email = email
            await db.commit()

        return PaymentInitializeResponse(
            authorization_url=(
                existing_transaction.authorization_url
                or ""
            ),
            access_code=(
                existing_transaction.access_code
                or ""
            ),
            reference=(
                existing_transaction.provider_reference
            ),
        )

    reference = generate_reference()
    amount_minor = amount_to_minor_units(
        Decimal(order.total)
    )

    try:
        initialization = await initialize_paystack_transaction(
            secret_key=paystack_secret_key,
            email=email,
            amount_minor=amount_minor,
            currency=str(order.currency).strip().upper(),
            reference=reference,
            callback_url=(
                f"{settings.FRONTEND_URL.rstrip('/')}"
                "/payment/processing"
            ),
            order_id=order.id,
            store_id=order.store_id,
            order_number=order.order_number,
        )
    except PaystackServiceError as error:
        _raise_paystack_error(error)

    transaction = Transaction(
        order_id=order.id,
        store_id=order.store_id,
        provider=PAYSTACK_PROVIDER,
        provider_reference=initialization.reference,
        payer_email=email,
        amount=order.total,
        currency=str(order.currency).strip().upper(),
        status="pending",
        authorization_url=initialization.authorization_url,
        access_code=initialization.access_code,
        raw_response=initialization.evidence,
    )

    order.customer_email = email
    order.payment_status = "pending"
    db.add(transaction)

    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "Payment setup is already in progress. "
                "Please try again shortly."
            ),
        ) from error

    return PaymentInitializeResponse(
        authorization_url=initialization.authorization_url,
        access_code=initialization.access_code,
        reference=initialization.reference,
    )


async def _authorize_reference(
    db: AsyncSession,
    reference: str,
) -> None:
    try:
        await require_authorized_payment_reference(
            db,
            provider=PAYSTACK_PROVIDER,
            reference=reference,
        )
    except PaymentConfirmationError as error:
        _raise_confirmation_error(error)


async def _confirm_verified_payment(
    db: AsyncSession,
    *,
    reference: str,
    secret_key: str,
    source: str,
) -> PaymentConfirmationResult:
    try:
        confirmation = await verify_paystack_transaction(
            secret_key=secret_key,
            reference=reference,
        )
    except PaystackServiceError as error:
        _raise_paystack_error(error)

    try:
        return await confirm_payment(
            db,
            confirmation=confirmation,
            source=source,
        )
    except PaymentConfirmationError as error:
        _raise_confirmation_error(error)


def _verification_response(
    result: PaymentConfirmationResult,
) -> PaymentVerificationResponse:
    return PaymentVerificationResponse(
        status=result.status,
        message=(
            "Payment verified successfully"
            if result.status == "success"
            else "Payment was not successful"
        ),
        order_id=result.order_id,
        order_number=result.order_number,
        store_slug=result.store_slug,
        payment_status=result.payment_status,
        fulfillment_status=result.fulfillment_status,
        order_status=result.order_status,
        inventory_deducted=result.inventory_deducted,
        amount=result.amount,
        currency=result.currency,
        already_confirmed=result.already_confirmed,
    )


@router.get(
    "/verify/{reference}",
    response_model=PaymentVerificationResponse,
)
async def verify_payment(
    reference: str,
    db: AsyncSession = Depends(get_db),
):
    paystack_secret_key = get_paystack_secret_key()

    try:
        normalized_reference = validate_paystack_reference(
            reference
        )
    except PaystackServiceError as error:
        _raise_paystack_error(error)

    await _authorize_reference(db, normalized_reference)
    result = await _confirm_verified_payment(
        db,
        reference=normalized_reference,
        secret_key=paystack_secret_key,
        source="redirect_verify",
    )

    return _verification_response(result)


@router.post("/webhook")
async def paystack_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    paystack_secret_key = get_paystack_secret_key()
    raw_body = await request.body()
    signature = request.headers.get(
        "x-paystack-signature"
    )

    if not verify_paystack_signature(
        raw_body,
        signature,
        paystack_secret_key,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid Paystack signature",
        )

    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid webhook payload",
        ) from error

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400,
            detail="Invalid webhook payload",
        )

    event = payload.get("event")

    if event != "charge.success":
        return {
            "status": "ignored",
            "message": "Webhook event ignored",
        }

    data = payload.get("data")

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=400,
            detail="Invalid webhook payload",
        )

    try:
        reference = validate_paystack_reference(
            data.get("reference")
        )
    except PaystackServiceError as error:
        _raise_paystack_error(error)

    try:
        await require_authorized_payment_reference(
            db,
            provider=PAYSTACK_PROVIDER,
            reference=reference,
        )
    except PaymentConfirmationError as error:
        if error.status_code == 404:
            return {
                "status": "ignored",
                "message": "Webhook event ignored",
            }

        _raise_confirmation_error(error)

    result = await _confirm_verified_payment(
        db,
        reference=reference,
        secret_key=paystack_secret_key,
        source="webhook",
    )

    return {
        "status": result.status,
        "message": (
            "Webhook processed successfully"
            if result.status == "success"
            else "Payment was not successful"
        ),
        "order_number": result.order_number,
        "payment_status": result.payment_status,
        "fulfillment_status": result.fulfillment_status,
        "order_status": result.order_status,
        "inventory_deducted": result.inventory_deducted,
        "already_confirmed": result.already_confirmed,
    }
