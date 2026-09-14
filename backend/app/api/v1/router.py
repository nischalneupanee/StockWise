from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    categories,
    employees,
    health,
    inventory,
    products,
    purchases,
    returns,
    sales,
    settings,
    suppliers,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(employees.router)
api_router.include_router(settings.router)
api_router.include_router(categories.router)
api_router.include_router(suppliers.router)
api_router.include_router(products.router)
api_router.include_router(inventory.router)
api_router.include_router(purchases.router)
api_router.include_router(sales.router)
api_router.include_router(returns.router)
