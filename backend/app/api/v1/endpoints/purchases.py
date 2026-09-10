import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.purchase import PurchaseStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.purchase import (
    PurchaseCancellationRequest,
    PurchaseCreateRequest,
    PurchaseListItemResponse,
    PurchaseReceiptCreateRequest,
    PurchaseReceiptResponse,
    PurchaseResponse,
    PurchaseSummaryResponse,
    PurchaseUpdateRequest,
)
from app.services import purchase_service, supplier_service

router = APIRouter(prefix="/purchases", tags=["Purchases"])


@router.get("/summary", response_model=PurchaseSummaryResponse)
async def get_purchase_summary(
    current_user: User = Depends(require_permission(Permission.PURCHASES_SUMMARY_READ)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseSummaryResponse:
    return await purchase_service.get_purchase_summary(db, current_user.business_id)


@router.get(
    "/suppliers/{supplier_id}/history",
    response_model=PaginatedResponse[PurchaseListItemResponse],
)
async def get_supplier_purchase_history(
    supplier_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PurchaseListItemResponse]:
    await supplier_service.get_supplier(db, current_user.business_id, supplier_id)
    return await purchase_service.list_purchases(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        supplier_id=supplier_id,
    )


@router.post("", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
async def create_purchase(
    payload: PurchaseCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PURCHASES_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseResponse:
    return await purchase_service.create_purchase(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=PaginatedResponse[PurchaseListItemResponse])
async def list_purchases(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    supplier_id: uuid.UUID | None = Query(default=None),
    status_filter: PurchaseStatus | None = Query(default=None, alias="status"),
    purchase_number: str | None = Query(default=None, max_length=40),
    order_date_from: date | None = Query(default=None),
    order_date_to: date | None = Query(default=None),
    sort_by: Literal[
        "order_date",
        "expected_delivery_date",
        "created_at",
        "grand_total",
        "purchase_number",
    ] = Query(default="created_at"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    current_user: User = Depends(require_permission(Permission.PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PurchaseListItemResponse]:
    return await purchase_service.list_purchases(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        supplier_id=supplier_id,
        status_filter=status_filter,
        purchase_number=purchase_number,
        order_date_from=order_date_from,
        order_date_to=order_date_to,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{purchase_id}", response_model=PurchaseResponse)
async def get_purchase(
    purchase_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseResponse:
    return await purchase_service.get_purchase(db, current_user.business_id, purchase_id)


@router.patch("/{purchase_id}", response_model=PurchaseResponse)
async def update_draft_purchase(
    purchase_id: uuid.UUID,
    payload: PurchaseUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PURCHASES_UPDATE)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseResponse:
    return await purchase_service.update_draft_purchase(
        db,
        current_user,
        purchase_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/{purchase_id}/order", response_model=PurchaseResponse)
async def order_purchase(
    purchase_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PURCHASES_ORDER)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseResponse:
    return await purchase_service.order_purchase(
        db,
        current_user,
        purchase_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/{purchase_id}/receipts",
    response_model=PurchaseReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
async def receive_purchase(
    purchase_id: uuid.UUID,
    payload: PurchaseReceiptCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.PURCHASES_RECEIVE)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseReceiptResponse:
    return await purchase_service.receive_purchase(
        db,
        current_user,
        purchase_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/{purchase_id}/cancel", response_model=PurchaseResponse)
async def cancel_purchase(
    purchase_id: uuid.UUID,
    payload: PurchaseCancellationRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PURCHASES_CANCEL)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseResponse:
    return await purchase_service.cancel_purchase(
        db,
        current_user,
        purchase_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/{purchase_id}/receipts", response_model=list[PurchaseReceiptResponse])
async def list_purchase_receipts(
    purchase_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> list[PurchaseReceiptResponse]:
    return await purchase_service.list_purchase_receipts(
        db, current_user.business_id, purchase_id
    )


@router.get(
    "/{purchase_id}/receipts/{receipt_id}",
    response_model=PurchaseReceiptResponse,
)
async def get_purchase_receipt(
    purchase_id: uuid.UUID,
    receipt_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseReceiptResponse:
    return await purchase_service.get_purchase_receipt(
        db, current_user.business_id, purchase_id, receipt_id
    )
