import hmac
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Order, Product, Store, Transaction
from app.services.notification_outbox import (
    enqueue_confirmed_payment_notifications,
)
from app.services.payment_capabilities import (
    ensure_store_can_use_tg_paystack,
)
from app.services.fulfillment import activate_paid_order_fulfillment


PAYSTACK_PROVIDER = "paystack"


class PaymentConfirmationError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class PaymentConfirmation:
    provider: str
    provider_transaction_id: str
    reference: str
    status: str
    amount_minor: int
    currency: str
    metadata_order_id: UUID
    metadata_store_id: UUID
    paid_at: datetime | None
    evidence: dict[str, object]


@dataclass(frozen=True)
class PaymentReferenceContext:
    transaction_id: UUID
    order_id: UUID
    store_id: UUID


@dataclass(frozen=True)
class PaymentConfirmationResult:
    status: str
    order_id: UUID
    order_number: str
    store_slug: str
    payment_status: str
    fulfillment_status: str
    order_status: str
    inventory_deducted: bool
    amount: Decimal
    currency: str
    already_confirmed: bool


def amount_to_minor_units(value: Decimal) -> int:
    try:
        amount = Decimal(value)
        quantized = amount.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise PaymentConfirmationError(
            "invalid_local_amount",
            "The order amount is invalid.",
        ) from error

    if amount != quantized or quantized < 0:
        raise PaymentConfirmationError(
            "invalid_local_amount",
            "The order amount cannot be represented in minor units.",
        )

    return int(quantized * 100)


def _same_text(left: object, right: object) -> bool:
    return hmac.compare_digest(str(left), str(right))


async def require_authorized_payment_reference(
    db: AsyncSession,
    *,
    provider: str,
    reference: str,
) -> PaymentReferenceContext:
    transaction_result = await db.execute(
        select(Transaction).where(
            Transaction.provider == provider,
            Transaction.provider_reference == reference,
        )
    )
    transaction = transaction_result.scalar_one_or_none()

    if transaction is None:
        raise PaymentConfirmationError(
            "transaction_not_found",
            "Transaction not found.",
            status_code=404,
        )

    order_result = await db.execute(
        select(Order).where(Order.id == transaction.order_id)
    )
    order = order_result.scalar_one_or_none()

    if order is None or transaction.store_id != order.store_id:
        raise PaymentConfirmationError(
            "payment_context_invalid",
            "Transaction not found.",
            status_code=404,
        )

    store_result = await db.execute(
        select(Store).where(Store.id == order.store_id)
    )
    store = store_result.scalar_one_or_none()

    if store is None:
        raise PaymentConfirmationError(
            "store_not_found",
            "Transaction not found.",
            status_code=404,
        )

    await ensure_store_can_use_tg_paystack(db, store)

    return PaymentReferenceContext(
        transaction_id=transaction.id,
        order_id=order.id,
        store_id=store.id,
    )


def _validate_confirmation_binding(
    *,
    confirmation: PaymentConfirmation,
    transaction: Transaction,
    order: Order,
) -> None:
    if confirmation.provider != PAYSTACK_PROVIDER:
        raise PaymentConfirmationError(
            "provider_mismatch",
            "Payment provider verification failed.",
        )

    if transaction.provider != confirmation.provider:
        raise PaymentConfirmationError(
            "provider_mismatch",
            "Payment provider verification failed.",
        )

    if not _same_text(
        transaction.provider_reference,
        confirmation.reference,
    ):
        raise PaymentConfirmationError(
            "reference_mismatch",
            "Payment reference verification failed.",
        )

    if transaction.order_id != order.id:
        raise PaymentConfirmationError(
            "order_mismatch",
            "Payment order verification failed.",
        )

    if transaction.store_id != order.store_id:
        raise PaymentConfirmationError(
            "store_mismatch",
            "Payment store verification failed.",
        )

    if confirmation.metadata_order_id != order.id:
        raise PaymentConfirmationError(
            "metadata_order_mismatch",
            "Payment order metadata verification failed.",
        )

    if confirmation.metadata_store_id != order.store_id:
        raise PaymentConfirmationError(
            "metadata_store_mismatch",
            "Payment store metadata verification failed.",
        )

    if Decimal(transaction.amount) != Decimal(order.total):
        raise PaymentConfirmationError(
            "local_amount_mismatch",
            "Stored payment amount verification failed.",
        )

    expected_minor = amount_to_minor_units(Decimal(order.total))

    if confirmation.amount_minor != expected_minor:
        raise PaymentConfirmationError(
            "amount_mismatch",
            "Payment amount verification failed.",
        )

    order_currency = str(order.currency).strip().upper()
    transaction_currency = str(transaction.currency).strip().upper()

    if (
        confirmation.currency != order_currency
        or transaction_currency != order_currency
    ):
        raise PaymentConfirmationError(
            "currency_mismatch",
            "Payment currency verification failed.",
        )

    if (
        transaction.provider_transaction_id is not None
        and not _same_text(
            transaction.provider_transaction_id,
            confirmation.provider_transaction_id,
        )
    ):
        raise PaymentConfirmationError(
            "provider_transaction_mismatch",
            "Provider transaction verification failed.",
        )


async def _deduct_inventory_once(
    db: AsyncSession,
    order: Order,
) -> None:
    if order.inventory_deducted:
        return

    quantities: dict[UUID, int] = {}

    for item in order.items:
        if getattr(item, "variant_id", None) is not None:
            continue
        quantities[item.product_id] = (
            quantities.get(item.product_id, 0)
            + int(item.quantity)
        )

    product_ids = sorted(quantities, key=str)
    products_by_id: dict[UUID, Product] = {}

    if product_ids:
        product_result = await db.execute(
            select(Product)
            .where(
                Product.id.in_(product_ids),
                Product.store_id == order.store_id,
            )
            .order_by(Product.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        products_by_id = {
            product.id: product
            for product in product_result.scalars().all()
        }

    for product_id, requested_quantity in quantities.items():
        product = products_by_id.get(product_id)

        if product is None:
            order.is_oversold = True
            continue

        if product.stock_quantity is None:
            continue

        if product.stock_quantity < requested_quantity:
            order.is_oversold = True
            product.stock_quantity = 0
        else:
            product.stock_quantity -= requested_quantity

    order.inventory_deducted = True


async def confirm_payment(
    db: AsyncSession,
    *,
    confirmation: PaymentConfirmation,
    source: str,
) -> PaymentConfirmationResult:
    if source not in {"redirect_verify", "webhook"}:
        raise PaymentConfirmationError(
            "invalid_confirmation_source",
            "Payment confirmation source is invalid.",
        )

    transaction_result = await db.execute(
        select(Transaction)
        .where(
            Transaction.provider == confirmation.provider,
            Transaction.provider_reference == confirmation.reference,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    transaction = transaction_result.scalar_one_or_none()

    if transaction is None:
        raise PaymentConfirmationError(
            "transaction_not_found",
            "Transaction not found.",
            status_code=404,
        )

    order_result = await db.execute(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == transaction.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    order = order_result.scalar_one_or_none()

    if order is None:
        raise PaymentConfirmationError(
            "order_not_found",
            "Order not found.",
            status_code=404,
        )

    store_result = await db.execute(
        select(Store).where(Store.id == order.store_id)
    )
    store = store_result.scalar_one_or_none()

    if store is None:
        raise PaymentConfirmationError(
            "store_not_found",
            "Store not found.",
            status_code=404,
        )

    await ensure_store_can_use_tg_paystack(db, store)
    _validate_confirmation_binding(
        confirmation=confirmation,
        transaction=transaction,
        order=order,
    )

    if transaction.status == "success":
        if confirmation.status != "success":
            raise PaymentConfirmationError(
                "provider_status_regression",
                "A confirmed payment cannot be downgraded.",
                status_code=409,
            )

        if not (
            order.payment_status == "paid"
            and order.payment_method == PAYSTACK_PROVIDER
            and order.inventory_deducted
        ):
            raise PaymentConfirmationError(
                "inconsistent_confirmation_state",
                "Stored payment confirmation state is inconsistent.",
                status_code=409,
            )

        if any(
            getattr(item, "variant_id", None) is not None
            for item in order.items
        ):
            await activate_paid_order_fulfillment(db, order)
        await enqueue_confirmed_payment_notifications(
            db,
            order=order,
            store=store,
            transaction=transaction,
        )
        await db.commit()

        return PaymentConfirmationResult(
            status="success",
            order_id=order.id,
            order_number=order.order_number,
            store_slug=store.slug,
            payment_status=order.payment_status,
            fulfillment_status=order.fulfillment_status,
            order_status=order.status,
            inventory_deducted=order.inventory_deducted,
            amount=order.total,
            currency=order.currency,
            already_confirmed=True,
        )

    if order.payment_status in {
        "paid",
        "partially_refunded",
        "refunded",
    }:
        raise PaymentConfirmationError(
            "order_already_paid",
            "The order has already been paid through another payment record.",
            status_code=409,
        )

    if order.status != "pending":
        raise PaymentConfirmationError(
            "order_not_pending",
            "The order is no longer awaiting payment.",
            status_code=409,
        )

    if confirmation.status != "success":
        transaction.raw_response = confirmation.evidence

        if confirmation.status in {"failed", "abandoned"}:
            transaction.status = confirmation.status
            transaction.failure_code = (
                f"provider_status_{confirmation.status}"
            )
            order.payment_status = "failed"
        else:
            transaction.status = "pending"

        await db.commit()

        return PaymentConfirmationResult(
            status=transaction.status,
            order_id=order.id,
            order_number=order.order_number,
            store_slug=store.slug,
            payment_status=order.payment_status,
            fulfillment_status=order.fulfillment_status,
            order_status=order.status,
            inventory_deducted=order.inventory_deducted,
            amount=order.total,
            currency=order.currency,
            already_confirmed=False,
        )

    await _deduct_inventory_once(db, order)

    transaction.raw_response = confirmation.evidence
    transaction.provider_transaction_id = (
        confirmation.provider_transaction_id
    )
    transaction.status = "success"
    transaction.confirmation_source = source
    transaction.failure_code = None
    transaction.verified_at = confirmation.paid_at

    order.payment_status = "paid"
    order.fulfillment_status = "awaiting_fulfillment"
    order.status = "paid"
    order.payment_method = PAYSTACK_PROVIDER
    order.paid_at = confirmation.paid_at

    # The durable outbox is written in the same transaction as confirmation.
    # No provider I/O occurs here, so notification delivery cannot weaken or
    # delay the payment confirmation path.
    await enqueue_confirmed_payment_notifications(
        db,
        order=order,
        store=store,
        transaction=transaction,
    )
    await db.commit()

    if any(
        getattr(item, "variant_id", None) is not None
        for item in order.items
    ):
        await activate_paid_order_fulfillment(db, order)
        await db.commit()

    return PaymentConfirmationResult(
        status="success",
        order_id=order.id,
        order_number=order.order_number,
        store_slug=store.slug,
        payment_status=order.payment_status,
        fulfillment_status=order.fulfillment_status,
        order_status=order.status,
        inventory_deducted=order.inventory_deducted,
        amount=order.total,
        currency=order.currency,
        already_confirmed=False,
    )
