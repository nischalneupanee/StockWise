import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.product import (
    ProductCreateRequest,
    ProductResponse,
    ProductStatusUpdateRequest,
    ProductUpdateRequest,
)
from app.services import product_service

router = APIRouter(prefix="/products", tags=["Products"])


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    return await product_service.create_product(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=PaginatedResponse[ProductResponse])
async def list_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    status_filter: EntityStatus | None = Query(default=None, alias="status"),
    low_stock: bool | None = Query(default=None),
    out_of_stock: bool | None = Query(default=None),
    min_price: Decimal | None = Query(default=None, ge=Decimal("0.00")),
    max_price: Decimal | None = Query(default=None, ge=Decimal("0.00")),
    sort_by: Literal[
        "name",
        "sku",
        "selling_price",
        "purchase_price",
        "current_stock",
        "created_at",
    ] = Query(default="created_at"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    current_user: User = Depends(require_permission(Permission.PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ProductResponse]:
    return await product_service.list_products(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        category_id=category_id,
        status_filter=status_filter,
        low_stock=low_stock,
        out_of_stock=out_of_stock,
        min_price=min_price,
        max_price=max_price,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    product = await product_service.get_product(
        db, current_user.business_id, product_id
    )
    return product_service._to_product_response(product)


@router.patch("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    return await product_service.update_product(
        db,
        current_user,
        product_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.patch("/{product_id}/status", response_model=ProductResponse)
async def update_product_status(
    product_id: uuid.UUID,
    payload: ProductStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    return await product_service.update_product_status(
        db,
        current_user,
        product_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.delete("/{product_id}", response_model=ProductResponse)
async def archive_product(
    product_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    """Safely archive a product instead of deleting historical inventory records."""
    return await product_service.update_product_status(
        db,
        current_user,
        product_id,
        ProductStatusUpdateRequest(status=EntityStatus.ARCHIVED),
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )
