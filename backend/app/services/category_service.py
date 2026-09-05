import math
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.category import Category
from app.models.product import Product
from app.models.user import User
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryResponse,
    CategoryStatusUpdateRequest,
    CategoryUpdateRequest,
    EntityStatus,
)
from app.schemas.common import PaginatedResponse
from app.services.audit_service import record_audit_event


async def get_category(
    db: AsyncSession, business_id: uuid.UUID, category_id: uuid.UUID
) -> Category:
    stmt = select(Category).where(
        Category.id == category_id, Category.business_id == business_id
    )
    category = (await db.execute(stmt)).scalar_one_or_none()
    if category is None:
        raise NotFoundError(message="Category not found.", code="CATEGORY_NOT_FOUND")
    return category


async def list_categories(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    status_filter: EntityStatus | None = None,
) -> PaginatedResponse[CategoryResponse]:
    filters = [Category.business_id == business_id]
    if search:
        filters.append(Category.name.ilike(f"%{search.strip()}%"))
    if status_filter is not None:
        filters.append(Category.status == str(status_filter))

    total = int(
        (await db.execute(select(func.count(Category.id)).where(*filters))).scalar_one()
    )
    stmt = (
        select(Category)
        .where(*filters)
        .order_by(Category.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return PaginatedResponse[CategoryResponse](
        items=[CategoryResponse.model_validate(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def create_category(
    db: AsyncSession,
    actor: User,
    payload: CategoryCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CategoryResponse:
    cleaned_name = payload.name.strip()
    if not cleaned_name:
        raise ConflictError(
            message="Category name cannot be blank.", code="INVALID_CATEGORY_NAME"
        )

    category = Category(
        business_id=actor.business_id,
        name=cleaned_name,
        description=payload.description,
        color=payload.color,
        status=str(EntityStatus.ACTIVE),
    )
    db.add(category)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            message=f"Category '{cleaned_name}' already exists.",
            code="CATEGORY_NAME_EXISTS",
        ) from exc

    await record_audit_event(
        db,
        event_type="CATEGORY_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="category",
        entity_id=category.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"name": category.name},
    )
    await db.commit()
    await db.refresh(category)
    return CategoryResponse.model_validate(category)


async def update_category(
    db: AsyncSession,
    actor: User,
    category_id: uuid.UUID,
    payload: CategoryUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CategoryResponse:
    category = await get_category(db, actor.business_id, category_id)
    if payload.name is not None:
        cleaned = payload.name.strip()
        if not cleaned:
            raise ConflictError(
                message="Category name cannot be blank.", code="INVALID_CATEGORY_NAME"
            )
        category.name = cleaned
    if payload.description is not None:
        category.description = payload.description
    if payload.color is not None:
        category.color = payload.color

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            message=f"Category '{category.name}' already exists.",
            code="CATEGORY_NAME_EXISTS",
        ) from exc

    await record_audit_event(
        db,
        event_type="CATEGORY_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="category",
        entity_id=category.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"name": category.name},
    )
    await db.commit()
    await db.refresh(category)
    return CategoryResponse.model_validate(category)


async def update_category_status(
    db: AsyncSession,
    actor: User,
    category_id: uuid.UUID,
    payload: CategoryStatusUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CategoryResponse:
    category = await get_category(db, actor.business_id, category_id)
    category.status = str(payload.status)
    category.archived_at = (
        datetime.now(UTC) if payload.status == EntityStatus.ARCHIVED else None
    )

    await record_audit_event(
        db,
        event_type=(
            "CATEGORY_ARCHIVED"
            if payload.status == EntityStatus.ARCHIVED
            else "CATEGORY_ACTIVATED"
        ),
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="category",
        entity_id=category.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"status": category.status},
    )
    await db.commit()
    await db.refresh(category)
    return CategoryResponse.model_validate(category)


async def delete_category(
    db: AsyncSession,
    actor: User,
    category_id: uuid.UUID,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Hard-delete a category only when no products reference it."""
    category = await get_category(db, actor.business_id, category_id)
    ref_count = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.business_id == actor.business_id,
                    Product.category_id == category.id,
                )
            )
        ).scalar_one()
    )
    if ref_count > 0:
        raise ConflictError(
            message=(
                "Cannot delete category because it is referenced by existing products. "
                "Archive the category or reassign products instead."
            ),
            code="CATEGORY_IN_USE",
            details={"product_count": ref_count},
        )

    await record_audit_event(
        db,
        event_type="CATEGORY_DELETED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="category",
        entity_id=category.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"name": category.name},
    )
    await db.delete(category)
    await db.commit()
