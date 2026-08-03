from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models import Product, ProductOrderField, Store
from app.schemas.product import PublicProductResponse
from app.schemas.store import StorePublicResponse
from app.services.payment_capabilities import (
    get_public_online_payment_flag,
)
from app.services.subscription import get_store_access_error


router = APIRouter(tags=["public"])


class PublicStorePayload(BaseModel):
    store: StorePublicResponse
    products: list[PublicProductResponse]


@router.get("/public/stores/{slug}", response_model=PublicStorePayload)
async def public_store(slug: str, db: AsyncSession = Depends(get_db)):
    store_result = await db.execute(
        select(Store).where(Store.slug == slug)
    )

    store = store_result.scalar_one_or_none()

    if not store:
        raise HTTPException(status_code=404, detail="Store not found")

    publication_status = (
        store.publication_status or "draft"
    ).lower().strip()

    if publication_status != "published":
        # Draft stores must not disclose their existence publicly.
        raise HTTPException(
            status_code=404,
            detail="Store not found",
        )

    access_error = get_store_access_error(store)

    if access_error:
        raise HTTPException(status_code=403, detail=access_error)

    store.can_receive_online_payments = (
        await get_public_online_payment_flag(
            db,
            store,
        )
    )

    products_result = await db.execute(
        select(Product)
        .options(
            selectinload(Product.order_fields).selectinload(
                ProductOrderField.options
            ),
            selectinload(Product.variants),
        )
        .where(
            Product.store_id == store.id,
            Product.is_active.is_(True),
        )
    )

    products = products_result.scalars().unique().all()

    return {
        "store": store,
        "products": products,
    }
