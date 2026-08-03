import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app.core.config import settings
from app.services.payment_capabilities import (
    PAYMENTS_UNAVAILABLE_DETAIL,
    tg_paystack_configuration_is_complete,
)
from app.services.payment_confirmation import (
    PAYSTACK_PROVIDER,
    PaymentConfirmation,
)


PAYSTACK_API_BASE_URL = "https://api.paystack.co"
_PAYSTACK_REFERENCE_PATTERN = re.compile(
    r"^[A-Za-z0-9.=-]{1,100}$"
)
_UNSIGNED_64_MAX = 18_446_744_073_709_551_615


class PaystackServiceError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class PaystackInitialization:
    authorization_url: str
    access_code: str
    reference: str
    evidence: dict[str, object]


def get_paystack_secret_key() -> str:
    if not tg_paystack_configuration_is_complete():
        raise PaystackServiceError(
            PAYMENTS_UNAVAILABLE_DETAIL,
            status_code=503,
        )

    return settings.PAYSTACK_SECRET_KEY


def validate_paystack_reference(reference: object) -> str:
    normalized = str(reference or "").strip()

    if not _PAYSTACK_REFERENCE_PATTERN.fullmatch(normalized):
        raise PaystackServiceError(
            "The payment reference is invalid.",
            status_code=400,
        )

    return normalized


def is_safe_paystack_checkout_url(value: object) -> bool:
    try:
        parsed = urlsplit(str(value))
    except ValueError:
        return False

    hostname = (parsed.hostname or "").lower()

    return bool(
        parsed.scheme == "https"
        and parsed.username is None
        and parsed.password is None
        and (
            hostname == "paystack.com"
            or hostname.endswith(".paystack.com")
        )
    )


def verify_paystack_signature(
    raw_body: bytes,
    signature: str | None,
    secret_key: str,
) -> bool:
    if not signature:
        return False

    candidate = signature.strip().lower()

    if len(candidate) != 128 or any(
        character not in "0123456789abcdef"
        for character in candidate
    ):
        return False

    expected = hmac.new(
        secret_key.encode("utf-8"),
        raw_body,
        hashlib.sha512,
    ).hexdigest()

    return hmac.compare_digest(expected, candidate)


def _response_json(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except (TypeError, ValueError) as error:
        raise PaystackServiceError(
            "Paystack returned an invalid response.",
            retryable=response.status_code >= 500,
        ) from error

    if not isinstance(payload, dict):
        raise PaystackServiceError(
            "Paystack returned an invalid response."
        )

    return payload


async def initialize_paystack_transaction(
    *,
    secret_key: str,
    email: str,
    amount_minor: int,
    currency: str,
    reference: str,
    callback_url: str,
    order_id: UUID,
    store_id: UUID,
    order_number: str,
) -> PaystackInitialization:
    normalized_reference = validate_paystack_reference(reference)
    payload = {
        "email": email,
        "amount": amount_minor,
        "currency": currency,
        "reference": normalized_reference,
        "callback_url": callback_url,
        "metadata": {
            "order_id": str(order_id),
            "store_id": str(store_id),
            "order_number": order_number,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"{PAYSTACK_API_BASE_URL}/transaction/initialize",
                headers={
                    "Authorization": f"Bearer {secret_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.RequestError as error:
        raise PaystackServiceError(
            "Paystack is temporarily unavailable.",
            status_code=503,
            retryable=True,
        ) from error

    data = _response_json(response)

    if response.status_code >= 500:
        raise PaystackServiceError(
            "Paystack is temporarily unavailable.",
            status_code=503,
            retryable=True,
        )

    if response.status_code >= 400 or data.get("status") is not True:
        raise PaystackServiceError(
            "Could not initialize payment.",
            status_code=400,
        )

    provider_data = data.get("data")

    if not isinstance(provider_data, dict):
        raise PaystackServiceError(
            "Paystack returned incomplete initialization data."
        )

    returned_reference = validate_paystack_reference(
        provider_data.get("reference")
    )

    if not hmac.compare_digest(
        normalized_reference,
        returned_reference,
    ):
        raise PaystackServiceError(
            "Paystack returned a mismatched payment reference."
        )

    authorization_url = str(
        provider_data.get("authorization_url") or ""
    ).strip()
    access_code = str(
        provider_data.get("access_code") or ""
    ).strip()

    if (
        not is_safe_paystack_checkout_url(authorization_url)
        or not access_code
        or len(access_code) > 255
    ):
        raise PaystackServiceError(
            "Paystack returned an unsafe payment link."
        )

    return PaystackInitialization(
        authorization_url=authorization_url,
        access_code=access_code,
        reference=returned_reference,
        evidence={
            "provider": PAYSTACK_PROVIDER,
            "operation": "initialize",
            "status": True,
            "reference": returned_reference,
        },
    )


def _parse_metadata(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value

    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as error:
            raise PaystackServiceError(
                "Paystack payment metadata is invalid."
            ) from error

        if isinstance(parsed, dict):
            return parsed

    raise PaystackServiceError(
        "Paystack payment metadata is missing."
    )


def _parse_provider_transaction_id(value: object) -> str:
    if isinstance(value, bool):
        raise PaystackServiceError(
            "Paystack transaction identity is invalid."
        )

    candidate = str(value or "").strip()

    if not candidate.isdigit():
        raise PaystackServiceError(
            "Paystack transaction identity is invalid."
        )

    numeric = int(candidate)

    if numeric <= 0 or numeric > _UNSIGNED_64_MAX:
        raise PaystackServiceError(
            "Paystack transaction identity is invalid."
        )

    return candidate


def _parse_paid_at(
    value: object,
    *,
    required: bool,
) -> datetime | None:
    if value is None and not required:
        return None

    if not isinstance(value, str) or not value.strip():
        raise PaystackServiceError(
            "Paystack payment timestamp is invalid."
        )

    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )
    except ValueError as error:
        raise PaystackServiceError(
            "Paystack payment timestamp is invalid."
        ) from error

    if parsed.tzinfo is None:
        raise PaystackServiceError(
            "Paystack payment timestamp is invalid."
        )

    return parsed


def normalize_paystack_verification(
    payload: dict[str, object],
) -> PaymentConfirmation:
    if payload.get("status") is not True:
        raise PaystackServiceError(
            "Paystack could not verify the payment."
        )

    data = payload.get("data")

    if not isinstance(data, dict):
        raise PaystackServiceError(
            "Paystack returned incomplete verification data."
        )

    reference = validate_paystack_reference(data.get("reference"))
    status = str(data.get("status") or "").strip().lower()

    if status not in {"success", "pending", "failed", "abandoned"}:
        raise PaystackServiceError(
            "Paystack returned an unsupported payment status."
        )

    amount = data.get("amount")

    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise PaystackServiceError(
            "Paystack returned an invalid payment amount."
        )

    currency = str(data.get("currency") or "").strip().upper()

    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise PaystackServiceError(
            "Paystack returned an invalid payment currency."
        )

    metadata = _parse_metadata(data.get("metadata"))

    try:
        metadata_order_id = UUID(
            str(metadata.get("order_id") or "")
        )
        metadata_store_id = UUID(
            str(metadata.get("store_id") or "")
        )
    except ValueError as error:
        raise PaystackServiceError(
            "Paystack payment metadata is invalid."
        ) from error

    provider_transaction_id = _parse_provider_transaction_id(
        data.get("id")
    )
    paid_at = _parse_paid_at(
        data.get("paid_at") or data.get("paidAt"),
        required=status == "success",
    )

    return PaymentConfirmation(
        provider=PAYSTACK_PROVIDER,
        provider_transaction_id=provider_transaction_id,
        reference=reference,
        status=status,
        amount_minor=amount,
        currency=currency,
        metadata_order_id=metadata_order_id,
        metadata_store_id=metadata_store_id,
        paid_at=paid_at,
        evidence={
            "provider": PAYSTACK_PROVIDER,
            "operation": "verify",
            "provider_transaction_id": provider_transaction_id,
            "reference": reference,
            "status": status,
            "amount": amount,
            "currency": currency,
            "metadata": {
                "order_id": str(metadata_order_id),
                "store_id": str(metadata_store_id),
            },
            "paid_at": paid_at.isoformat() if paid_at else None,
        },
    )


async def verify_paystack_transaction(
    *,
    secret_key: str,
    reference: str,
) -> PaymentConfirmation:
    normalized_reference = validate_paystack_reference(reference)

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                f"{PAYSTACK_API_BASE_URL}/transaction/verify/"
                f"{normalized_reference}",
                headers={
                    "Authorization": f"Bearer {secret_key}",
                },
            )
    except httpx.RequestError as error:
        raise PaystackServiceError(
            "Paystack verification is temporarily unavailable.",
            status_code=503,
            retryable=True,
        ) from error

    if response.status_code >= 500:
        raise PaystackServiceError(
            "Paystack verification is temporarily unavailable.",
            status_code=503,
            retryable=True,
        )

    payload = _response_json(response)

    if response.status_code >= 400:
        raise PaystackServiceError(
            "Paystack could not verify the payment.",
            status_code=400,
        )

    return normalize_paystack_verification(payload)
