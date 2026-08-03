import base64
import binascii
import hashlib
import hmac
import json
import secrets
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


_PAYLOAD_VERSION = "v1"
_MAX_PAYLOAD_BYTES = 16 * 1024


class FulfillmentCryptoError(Exception):
    pass


class FulfillmentEncryptionUnavailable(FulfillmentCryptoError):
    pass


class FulfillmentPayloadInvalid(FulfillmentCryptoError):
    pass


def _decode_encryption_key(value: str | None = None) -> bytes:
    candidate = str(
        settings.FULFILLMENT_ENCRYPTION_KEY
        if value is None
        else value
    ).strip()

    if not candidate:
        raise FulfillmentEncryptionUnavailable(
            "Secure fulfillment is not configured."
        )

    if any(character.isspace() for character in candidate):
        raise FulfillmentEncryptionUnavailable(
            "Secure fulfillment encryption configuration is invalid."
        )

    padding = "=" * (-len(candidate) % 4)

    try:
        decoded = base64.b64decode(
            candidate + padding,
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError) as error:
        raise FulfillmentEncryptionUnavailable(
            "Secure fulfillment encryption configuration is invalid."
        ) from error

    if len(decoded) != 32:
        raise FulfillmentEncryptionUnavailable(
            "Secure fulfillment encryption configuration is invalid."
        )

    return decoded


def _canonical_payload(payload: Mapping[str, Any]) -> bytes:
    if not isinstance(payload, Mapping) or not payload:
        raise FulfillmentPayloadInvalid(
            "A non-empty fulfillment payload object is required."
        )

    try:
        encoded = json.dumps(
            dict(payload),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise FulfillmentPayloadInvalid(
            "The fulfillment payload is invalid."
        ) from error

    if len(encoded) > _MAX_PAYLOAD_BYTES:
        raise FulfillmentPayloadInvalid(
            "The fulfillment payload is too large."
        )

    return encoded


def _associated_data(
    *,
    store_id: UUID,
    context: str,
) -> bytes:
    normalized_context = str(context).strip()

    if not normalized_context or len(normalized_context) > 200:
        raise FulfillmentPayloadInvalid(
            "The fulfillment encryption context is invalid."
        )

    return (
        f"storeplug:fulfillment:{_PAYLOAD_VERSION}:"
        f"{store_id}:{normalized_context}"
    ).encode("utf-8")


def encrypt_fulfillment_payload(
    payload: Mapping[str, Any],
    *,
    store_id: UUID,
    context: str,
) -> str:
    key = _decode_encryption_key()
    plaintext = _canonical_payload(payload)
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(
        nonce,
        plaintext,
        _associated_data(
            store_id=store_id,
            context=context,
        ),
    )

    return ".".join(
        (
            _PAYLOAD_VERSION,
            base64.urlsafe_b64encode(nonce).decode("ascii").rstrip("="),
            base64.urlsafe_b64encode(ciphertext).decode("ascii").rstrip("="),
        )
    )


def decrypt_fulfillment_payload(
    sealed_payload: str,
    *,
    store_id: UUID,
    context: str,
) -> dict[str, Any]:
    key = _decode_encryption_key()
    parts = str(sealed_payload or "").split(".")

    if len(parts) != 3 or parts[0] != _PAYLOAD_VERSION:
        raise FulfillmentPayloadInvalid(
            "The secure fulfillment payload is invalid."
        )

    try:
        nonce = base64.b64decode(
            parts[1] + "=" * (-len(parts[1]) % 4),
            altchars=b"-_",
            validate=True,
        )
        ciphertext = base64.b64decode(
            parts[2] + "=" * (-len(parts[2]) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError) as error:
        raise FulfillmentPayloadInvalid(
            "The secure fulfillment payload is invalid."
        ) from error

    if len(nonce) != 12 or not ciphertext:
        raise FulfillmentPayloadInvalid(
            "The secure fulfillment payload is invalid."
        )

    try:
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _associated_data(
                store_id=store_id,
                context=context,
            ),
        )
        payload = json.loads(plaintext.decode("utf-8"))
    except (
        InvalidTag,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as error:
        raise FulfillmentPayloadInvalid(
            "The secure fulfillment payload could not be authenticated."
        ) from error

    if not isinstance(payload, dict) or not payload:
        raise FulfillmentPayloadInvalid(
            "The secure fulfillment payload is invalid."
        )

    return payload


def fingerprint_fulfillment_payload(
    payload: Mapping[str, Any],
    *,
    store_id: UUID,
) -> str:
    key = _decode_encryption_key()
    canonical = _canonical_payload(payload)
    fingerprint_key = hmac.new(
        key,
        b"storeplug:fulfillment:fingerprint:v1",
        hashlib.sha256,
    ).digest()

    return hmac.new(
        fingerprint_key,
        str(store_id).encode("ascii") + b"\x00" + canonical,
        hashlib.sha256,
    ).hexdigest()


def generate_delivery_token() -> str:
    return secrets.token_urlsafe(32)


def hash_delivery_token(token: str) -> str:
    candidate = str(token or "").strip()

    if not 32 <= len(candidate) <= 200:
        raise FulfillmentPayloadInvalid(
            "The delivery token is invalid."
        )

    return hashlib.sha256(candidate.encode("utf-8")).hexdigest()
