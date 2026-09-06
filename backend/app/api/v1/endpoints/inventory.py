import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.inventory import MovementType
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    InventoryMovementResponse,
    InventoryOverviewItem,
    InventorySummaryResponse,
    StockAdjustmentRequest,
    StockAdjustmentResponse,
)
from app.services import inventory_service

router = APIRouter(prefix="/inventory", tags=["Inventory"])


@router.get("", response_model=PaginatedResponse[InventoryOverviewItem])
async def list_inventory_overview(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.INVENTORY_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[InventoryOverviewItem]:
    return await inventory_service.list_inventory_overview(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        category_id=category_id,
    )


@router.get("/summary", response_model=InventorySummaryResponse)
async def get_inventory_summary(
    current_user: User = Depends(require_permission(Permission.INVENTORY_VALUATION_READ)),
    db: AsyncSession = Depends(get_db),
) -> InventorySummaryResponse:
    """Return real database-derived stock counts and inventory valuation."""
    return await inventory_service.get_inventory_summary(db, current_user.business_id)


@router.get("/low-stock", response_model=PaginatedResponse[InventoryOverviewItem])
async def list_low_stock(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.INVENTORY_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[InventoryOverviewItem]:
    return await inventory_service.list_inventory_overview(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        stock_filter="low_stock",
    )


@router.get("/out-of-stock", response_model=PaginatedResponse[InventoryOverviewItem])
async def list_out_of_stock(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.INVENTORY_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[InventoryOverviewItem]:
    return await inventory_service.list_inventory_overview(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        stock_filter="out_of_stock",
    )


@router.get("/movements", response_model=PaginatedResponse[InventoryMovementResponse])
async def list_movements(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    product_id: uuid.UUID | None = Query(default=None),
    movement_type: MovementType | None = Query(default=None),
    actor_id: uuid.UUID | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.INVENTORY_MOVEMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[InventoryMovementResponse]:
    return await inventory_service.list_movements(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        product_id=product_id,
        movement_type=movement_type,
        actor_id=actor_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/movements/{movement_id}", response_model=InventoryMovementResponse)
async def get_movement(
    movement_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVENTORY_MOVEMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> InventoryMovementResponse:
    return await inventory_service.get_movement(
        db, current_user.business_id, movement_id
    )


@router.post(
    "/adjustments",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_200_OK,
)
async def adjust_stock(
    payload: StockAdjustmentRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.INVENTORY_ADJUST)),
    db: AsyncSession = Depends(get_db),
) -> StockAdjustmentResponse:
    """Atomically adjust product stock and append an immutable InventoryMovement."""
    return await inventory_service.adjust_stock(
        db,
        current_user,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )
