import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.models.business import BusinessSetting
from app.models.category import Category
from app.models.product import Product
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.product import (
    ProductCreateRequest,
    ProductResponse,
    ProductStatusUpdateRequest,
    ProductUpdateRequest,
)
from app.services import inventory_service, notification_service
from app.services.audit_service import record_audit_event

_PRODUCT_SORT_COLUMNS = {
    "name": Product.name,
    "sku": Product.sku,
    "selling_price": Product.selling_price,
    "purchase_price": Product.purchase_price,
    "current_stock": Product.current_stock,
    "created_at": Product.created_at,
}


def _to_product_response(product: Product) -> ProductResponse:
    return ProductResponse(
        id=product.id,
        business_id=product.business_id,
        category_id=product.category_id,
        category_name=product.category.name if product.category else None,
        name=product.name,
        description=product.description,
        sku=product.sku,
        barcode=product.barcode,
        purchase_price=product.purchase_price,
        selling_price=product.selling_price,
        current_stock=product.current_stock,
        min_stock_threshold=product.min_stock_threshold,
        unit=product.unit,
        image_url=product.image_url,
        status=product.status,
        stock_status=inventory_service.compute_stock_status(
            product.current_stock, product.min_stock_threshold
        ),
        created_at=product.created_at,
        updated_at=product.updated_at,
        archived_at=product.archived_at,
    )


async def _validate_category_for_assignment(
    db: AsyncSession, business_id: uuid.UUID, category_id: uuid.UUID
) -> Category:
    category = (
        await db.execute(
            select(Category).where(Category.id == category_id, Category.business_id == business_id)
        )
    ).scalar_one_or_none()
    if category is None:
        raise NotFoundError(message="Category not found.", code="CATEGORY_NOT_FOUND")
    if category.status == str(EntityStatus.ARCHIVED):
        raise StockWiseError(
            message="Cannot assign an archived category to a product.",
            code="ARCHIVED_CATEGORY_ASSIGNMENT",
            status_code=400,
        )
    return category


def _map_product_integrity_error(exc: IntegrityError) -> ConflictError:
    msg = str(exc.orig).lower()
    if "barcode" in msg:
        return ConflictError(
            message="A product with this barcode already exists.",
            code="DUPLICATE_BARCODE",
        )
    return ConflictError(
        message="A product with this SKU already exists.",
        code="DUPLICATE_SKU",
    )


async def get_product(db: AsyncSession, business_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    stmt = (
        select(Product)
        .options(selectinload(Product.category))
        .where(Product.id == product_id, Product.business_id == business_id)
    )
    product = (await db.execute(stmt)).scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found.", code="PRODUCT_NOT_FOUND")
    return product


async def list_products(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    status_filter: EntityStatus | None = None,
    low_stock: bool | None = None,
    out_of_stock: bool | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> PaginatedResponse[ProductResponse]:
    filters = [Product.business_id == business_id]
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.barcode.ilike(pattern),
            )
        )
    if category_id is not None:
        filters.append(Product.category_id == category_id)
    if status_filter is not None:
        filters.append(Product.status == str(status_filter))
    if low_stock is True:
        filters.append(
            and_(
                Product.current_stock > 0,
                Product.current_stock <= Product.min_stock_threshold,
            )
        )
    if out_of_stock is True:
        filters.append(Product.current_stock == 0)
    if min_price is not None:
        filters.append(Product.selling_price >= min_price)
    if max_price is not None:
        filters.append(Product.selling_price <= max_price)

    total = int((await db.execute(select(func.count(Product.id)).where(*filters))).scalar_one())
    sort_col = _PRODUCT_SORT_COLUMNS.get(sort_by, Product.created_at)
    order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()

    stmt = (
        select(Product)
        .options(selectinload(Product.category))
        .where(*filters)
        .order_by(order_expr)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return PaginatedResponse[ProductResponse](
        items=[_to_product_response(p) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def create_product(
    db: AsyncSession,
    actor: User,
    payload: ProductCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ProductResponse:
    category: Category | None = None
    if payload.category_id is not None:
        category = await _validate_category_for_assignment(
            db, actor.business_id, payload.category_id
        )

    effective_threshold = payload.min_stock_threshold
    if effective_threshold is None:
        setting_threshold = (
            await db.execute(
                select(BusinessSetting.default_low_stock_threshold).where(
                    BusinessSetting.business_id == actor.business_id
                )
            )
        ).scalar_one_or_none()
        effective_threshold = int(setting_threshold) if setting_threshold is not None else 10

    product = Product(
        business_id=actor.business_id,
        category_id=payload.category_id,
        name=payload.name.strip(),
        description=payload.description,
        sku=payload.sku,
        barcode=payload.barcode,
        purchase_price=payload.purchase_price,
        selling_price=payload.selling_price,
        current_stock=0,
        min_stock_threshold=effective_threshold,
        unit=payload.unit.strip(),
        image_url=payload.image_url,
        status=str(EntityStatus.ACTIVE),
    )
    db.add(product)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _map_product_integrity_error(exc) from exc

    product.category = category

    await record_audit_event(
        db,
        event_type="PRODUCT_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"sku": product.sku, "name": product.name},
    )

    if payload.opening_stock > 0:
        await inventory_service.record_opening_stock(
            db,
            actor,
            product,
            payload.opening_stock,
            request_id=request_id,
            ip_address=ip_address,
        )

    await db.commit()
    await db.refresh(product)
    product.category = category
    return _to_product_response(product)


async def update_product(
    db: AsyncSession,
    actor: User,
    product_id: uuid.UUID,
    payload: ProductUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ProductResponse:
    product = await get_product(db, actor.business_id, product_id)

    if payload.category_id is not None and payload.category_id != product.category_id:
        category = await _validate_category_for_assignment(
            db, actor.business_id, payload.category_id
        )
        product.category_id = category.id
        product.category = category

    for field_name in (
        "description",
        "sku",
        "barcode",
        "purchase_price",
        "selling_price",
        "min_stock_threshold",
        "image_url",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(product, field_name, val)

    if payload.name is not None:
        product.name = payload.name.strip()
    if payload.unit is not None:
        product.unit = payload.unit.strip()

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _map_product_integrity_error(exc) from exc

    await record_audit_event(
        db,
        event_type="PRODUCT_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"sku": product.sku},
    )
    if payload.min_stock_threshold is not None:
        await notification_service.queue_stock_transitions(
            db,
            business_id=actor.business_id,
            transitions=[(product, product.current_stock, product.current_stock)],
        )

    cat = product.category
    await db.commit()
    await db.refresh(product)
    product.category = cat
    return _to_product_response(product)


async def update_product_status(
    db: AsyncSession,
    actor: User,
    product_id: uuid.UUID,
    payload: ProductStatusUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ProductResponse:
    product = await get_product(db, actor.business_id, product_id)
    cat = product.category
    product.status = str(payload.status)
    product.archived_at = datetime.now(UTC) if payload.status == EntityStatus.ARCHIVED else None

    await record_audit_event(
        db,
        event_type=(
            "PRODUCT_ARCHIVED" if payload.status == EntityStatus.ARCHIVED else "PRODUCT_ACTIVATED"
        ),
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"sku": product.sku, "status": product.status},
    )
    await db.commit()
    await db.refresh(product)
    product.category = cat
    return _to_product_response(product)
