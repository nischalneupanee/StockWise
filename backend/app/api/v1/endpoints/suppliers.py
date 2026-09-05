import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.supplier import (
    SupplierCreateRequest,
    SupplierResponse,
    SupplierStatusUpdateRequest,
    SupplierUpdateRequest,
)
from app.services import supplier_service

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


@router.post("", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
async def create_supplier(
    payload: SupplierCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierResponse:
    return await supplier_service.create_supplier(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=PaginatedResponse[SupplierResponse])
async def list_suppliers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=150),
    status_filter: EntityStatus | None = Query(default=None, alias="status"),
    sort_by: Literal["name", "created_at", "updated_at"] = Query(default="name"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SupplierResponse]:
    return await supplier_service.list_suppliers(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        status_filter=status_filter,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{supplier_id}", response_model=SupplierResponse)
async def get_supplier(
    supplier_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierResponse:
    supplier = await supplier_service.get_supplier(
        db, current_user.business_id, supplier_id
    )
    return SupplierResponse.model_validate(supplier)


@router.patch("/{supplier_id}", response_model=SupplierResponse)
async def update_supplier(
    supplier_id: uuid.UUID,
    payload: SupplierUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierResponse:
    return await supplier_service.update_supplier(
        db,
        current_user,
        supplier_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.patch("/{supplier_id}/status", response_model=SupplierResponse)
async def update_supplier_status(
    supplier_id: uuid.UUID,
    payload: SupplierStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierResponse:
    return await supplier_service.update_supplier_status(
        db,
        current_user,
        supplier_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.delete("/{supplier_id}", response_model=SupplierResponse)
async def archive_supplier(
    supplier_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIERS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierResponse:
    """Safely archive a supplier instead of hard-deleting historical records."""
    return await supplier_service.update_supplier_status(
        db,
        current_user,
        supplier_id,
        SupplierStatusUpdateRequest(status=EntityStatus.ARCHIVED),
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )
