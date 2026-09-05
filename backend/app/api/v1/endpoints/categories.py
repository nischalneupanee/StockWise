import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryResponse,
    CategoryStatusUpdateRequest,
    CategoryUpdateRequest,
    EntityStatus,
)
from app.schemas.common import MessageResponse, PaginatedResponse
from app.services import category_service

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CategoryResponse:
    return await category_service.create_category(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=PaginatedResponse[CategoryResponse])
async def list_categories(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    status_filter: EntityStatus | None = Query(default=None, alias="status"),
    current_user: User = Depends(require_permission(Permission.PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[CategoryResponse]:
    return await category_service.list_categories(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        status_filter=status_filter,
    )


@router.get("/{category_id}", response_model=CategoryResponse)
async def get_category(
    category_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> CategoryResponse:
    category = await category_service.get_category(
        db, current_user.business_id, category_id
    )
    return CategoryResponse.model_validate(category)


@router.patch("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CategoryResponse:
    return await category_service.update_category(
        db,
        current_user,
        category_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.patch("/{category_id}/status", response_model=CategoryResponse)
async def update_category_status(
    category_id: uuid.UUID,
    payload: CategoryStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> CategoryResponse:
    return await category_service.update_category_status(
        db,
        current_user,
        category_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.delete("/{category_id}", response_model=MessageResponse)
async def delete_category(
    category_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_permission(Permission.PRODUCTS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await category_service.delete_category(
        db,
        current_user,
        category_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )
    return MessageResponse(message="Category deleted successfully.")
