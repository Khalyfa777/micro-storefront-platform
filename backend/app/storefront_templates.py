from __future__ import annotations

from typing import Final, Literal, get_args


StorefrontTemplateKey = Literal[
    "legacy",
    "compact",
    "showcase",
    "grid",
    "catalogue",
    "editorial",
]

SellerSelectableStorefrontTemplateKey = Literal[
    "compact",
    "showcase",
    "grid",
    "catalogue",
    "editorial",
]

STOREFRONT_TEMPLATE_KEYS: Final[
    tuple[StorefrontTemplateKey, ...]
] = get_args(StorefrontTemplateKey)

LEGACY_STOREFRONT_TEMPLATE: Final[
    StorefrontTemplateKey
] = "legacy"

SELLER_SELECTABLE_STOREFRONT_TEMPLATES: Final[
    tuple[
        SellerSelectableStorefrontTemplateKey,
        ...,
    ]
] = get_args(
    SellerSelectableStorefrontTemplateKey
)


def is_storefront_template_key(
    value: object,
) -> bool:
    return (
        isinstance(value, str)
        and value in STOREFRONT_TEMPLATE_KEYS
    )


def is_seller_selectable_storefront_template(
    value: object,
) -> bool:
    return (
        isinstance(value, str)
        and value
        in SELLER_SELECTABLE_STOREFRONT_TEMPLATES
    )
