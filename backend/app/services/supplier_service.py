import math
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.supplier import (
    SupplierCreateRequest,
    SupplierResponse,
    SupplierStatusUpdateRequest,
    SupplierUpdateRequest,
)
from app.services.audit_service import record_audit_event

_SUPPLIER_SORT_COLUMNS = {
    "name": Supplier.name,
    "created_at": Supplier.created_at,
    "updated_at": Supplier.updated_at,
}


async def get_supplier(
    db: AsyncSession, business_id: uuid.UUID, supplier_id: uuid.UUID
) -> Supplier:
    stmt = select(Supplier).where(
        Supplier.id == supplier_id, Supplier.business_id == business_id
    )
    supplier = (await db.execute(stmt)).scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")
    return supplier


async def list_suppliers(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    status_filter: EntityStatus | None = None,
    sort_by: str = "name",
    sort_order: str = "asc",
) -> PaginatedResponse[SupplierResponse]:
    filters = [Supplier.business_id == business_id]
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Supplier.name.ilike(pattern),
                Supplier.contact_person.ilike(pattern),
                Supplier.email.ilike(pattern),
                Supplier.phone.ilike(pattern),
            )
        )
    if status_filter is not None:
        filters.append(Supplier.status == str(status_filter))

    total = int(
        (await db.execute(select(func.count(Supplier.id)).where(*filters))).scalar_one()
    )

    sort_col = _SUPPLIER_SORT_COLUMNS.get(sort_by, Supplier.name)
    order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()

    stmt = (
        select(Supplier)
        .where(*filters)
        .order_by(order_expr)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return PaginatedResponse[SupplierResponse](
        items=[SupplierResponse.model_validate(s) for s in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def create_supplier(
    db: AsyncSession,
    actor: User,
    payload: SupplierCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierResponse:
    supplier = Supplier(
        business_id=actor.business_id,
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip() if payload.contact_person else None,
        email=payload.email.strip().lower() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        address=payload.address,
        tax_reference=payload.tax_reference,
        notes=payload.notes,
        status=str(EntityStatus.ACTIVE),
    )
    db.add(supplier)
    await db.flush()

    await record_audit_event(
        db,
        event_type="SUPPLIER_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier",
        entity_id=supplier.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"name": supplier.name},
    )
    await db.commit()
    await db.refresh(supplier)
    return SupplierResponse.model_validate(supplier)


async def update_supplier(
    db: AsyncSession,
    actor: User,
    supplier_id: uuid.UUID,
    payload: SupplierUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierResponse:
    supplier = await get_supplier(db, actor.business_id, supplier_id)
    if payload.name is not None:
        supplier.name = payload.name.strip()
    if payload.contact_person is not None:
        supplier.contact_person = payload.contact_person.strip() or None
    if payload.email is not None:
        supplier.email = payload.email.strip().lower()
    if payload.phone is not None:
        supplier.phone = payload.phone.strip() or None
    if payload.address is not None:
        supplier.address = payload.address
    if payload.tax_reference is not None:
        supplier.tax_reference = payload.tax_reference
    if payload.notes is not None:
        supplier.notes = payload.notes

    await record_audit_event(
        db,
        event_type="SUPPLIER_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier",
        entity_id=supplier.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"name": supplier.name},
    )
    await db.commit()
    await db.refresh(supplier)
    return SupplierResponse.model_validate(supplier)


async def update_supplier_status(
    db: AsyncSession,
    actor: User,
    supplier_id: uuid.UUID,
    payload: SupplierStatusUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierResponse:
    supplier = await get_supplier(db, actor.business_id, supplier_id)
    supplier.status = str(payload.status)
    supplier.archived_at = (
        datetime.now(UTC) if payload.status == EntityStatus.ARCHIVED else None
    )

    await record_audit_event(
        db,
        event_type=(
            "SUPPLIER_ARCHIVED"
            if payload.status == EntityStatus.ARCHIVED
            else "SUPPLIER_ACTIVATED"
        ),
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier",
        entity_id=supplier.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"status": supplier.status},
    )
    await db.commit()
    await db.refresh(supplier)
    return SupplierResponse.model_validate(supplier)
