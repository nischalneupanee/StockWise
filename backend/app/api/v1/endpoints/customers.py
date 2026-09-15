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
from app.schemas.customer import (
    CustomerCreateRequest,
    CustomerHistoryResponse,
    CustomerResponse,
    CustomerStatusUpdateRequest,
    CustomerUpdateRequest,
)
from app.services import customer_service

router = APIRouter(prefix="/customers", tags=["Customers"])


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    return (
        getattr(request.state, "request_id", None),
        request.client.host if request.client else None,
    )


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    request_id, ip_address = _request_meta(request)
    return await customer_service.create_customer(
        db,
        current_user,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.get("", response_model=PaginatedResponse[CustomerResponse])
async def list_customers(
    search: str | None = Query(default=None, max_length=150),
    status_filter: EntityStatus | None = Query(default=None, alias="status"),
    sort_by: Literal["name", "created_at", "status"] = Query(default="name"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[CustomerResponse]:
    return await customer_service.list_customers(
        db,
        current_user.business_id,
        search=search,
        status=status_filter,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_READ)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    customer = await customer_service.get_customer(db, current_user.business_id, customer_id)
    return CustomerResponse.model_validate(customer)


@router.get("/{customer_id}/history", response_model=CustomerHistoryResponse)
async def get_customer_history(
    customer_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.REPORTS_CUSTOMERS_READ)),
    db: AsyncSession = Depends(get_db),
) -> CustomerHistoryResponse:
    return await customer_service.get_customer_history(
        db,
        current_user.business_id,
        customer_id,
        page=page,
        page_size=page_size,
    )


@router.patch("/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    request_id, ip_address = _request_meta(request)
    return await customer_service.update_customer(
        db,
        current_user,
        customer_id,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.patch("/{customer_id}/status", response_model=CustomerResponse)
async def update_customer_status(
    customer_id: uuid.UUID,
    payload: CustomerStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    request_id, ip_address = _request_meta(request)
    return await customer_service.update_customer_status(
        db,
        current_user,
        customer_id,
        payload.status,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.delete("/{customer_id}", response_model=CustomerResponse)
async def archive_customer(
    customer_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_permission(Permission.CUSTOMERS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    request_id, ip_address = _request_meta(request)
    return await customer_service.update_customer_status(
        db,
        current_user,
        customer_id,
        EntityStatus.ARCHIVED,
        request_id=request_id,
        ip_address=ip_address,
    )
