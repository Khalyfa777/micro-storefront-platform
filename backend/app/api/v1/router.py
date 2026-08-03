from fastapi import APIRouter
from app.api.v1 import (
    auth,
    fulfillment,
    fulfillment_operations,
    invitations,
    orders,
    payments,
    products,
    public,
    seller_accounts,
    seller_onboarding_settings,
    sellers,
    store_publication,
    stores,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(stores.router)
api_router.include_router(products.router)
api_router.include_router(public.router)
api_router.include_router(orders.router)
api_router.include_router(payments.router)
api_router.include_router(fulfillment.router)
api_router.include_router(fulfillment_operations.router)
api_router.include_router(sellers.router)
api_router.include_router(invitations.router)
api_router.include_router(seller_accounts.router)
api_router.include_router(seller_onboarding_settings.router)
api_router.include_router(store_publication.router)
