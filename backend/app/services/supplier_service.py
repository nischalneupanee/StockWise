import math
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.purchase import Purchase, PurchaseReceipt, PurchaseStatus
from app.models.supplier import Supplier
from app.models.supplier_finance import (
    SupplierCreditStatus,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierPaymentStatus,
    SupplierReturn,
    SupplierReturnStatus,
)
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
    stmt = select(Supplier).where(Supplier.id == supplier_id, Supplier.business_id == business_id)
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

    total = int((await db.execute(select(func.count(Supplier.id)).where(*filters))).scalar_one())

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

    supplier_ids = [s.id for s in rows]
    received_map: dict[uuid.UUID, Decimal] = {}
    credit_map: dict[uuid.UUID, Decimal] = {}
    payment_map: dict[uuid.UUID, Decimal] = {}
    last_po_map: dict[uuid.UUID, date | None] = {}

    if supplier_ids:
        rec_rows = (
            await db.execute(
                select(
                    Purchase.supplier_id,
                    func.coalesce(func.sum(PurchaseReceipt.total_received_value), 0),
                )
                .join(Purchase, Purchase.id == PurchaseReceipt.purchase_id)
                .where(
                    Purchase.business_id == business_id,
                    Purchase.supplier_id.in_(supplier_ids),
                )
                .group_by(Purchase.supplier_id)
            )
        ).all()
        received_map = {r[0]: Decimal(r[1]) for r in rec_rows}

        cred_rows = (
            await db.execute(
                select(
                    SupplierReturn.supplier_id,
                    func.coalesce(func.sum(SupplierReturn.accepted_credit_amount), 0),
                )
                .where(
                    SupplierReturn.business_id == business_id,
                    SupplierReturn.supplier_id.in_(supplier_ids),
                    SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                    SupplierReturn.credit_status.in_(
                        [
                            str(SupplierCreditStatus.CONFIRMED),
                            str(SupplierCreditStatus.PARTIALLY_ACCEPTED),
                        ]
                    ),
                )
                .group_by(SupplierReturn.supplier_id)
            )
        ).all()
        credit_map = {r[0]: Decimal(r[1]) for r in cred_rows}

        pay_rows = (
            await db.execute(
                select(
                    SupplierPayment.supplier_id,
                    func.coalesce(func.sum(SupplierPaymentAllocation.allocated_amount), 0),
                )
                .join(
                    SupplierPayment,
                    SupplierPayment.id == SupplierPaymentAllocation.payment_id,
                )
                .where(
                    SupplierPayment.business_id == business_id,
                    SupplierPayment.supplier_id.in_(supplier_ids),
                    SupplierPayment.status == str(SupplierPaymentStatus.POSTED),
                )
                .group_by(SupplierPayment.supplier_id)
            )
        ).all()
        payment_map = {r[0]: Decimal(r[1]) for r in pay_rows}

        po_rows = (
            await db.execute(
                select(Purchase.supplier_id, func.max(Purchase.order_date))
                .where(
                    Purchase.business_id == business_id,
                    Purchase.supplier_id.in_(supplier_ids),
                    Purchase.status != str(PurchaseStatus.CANCELLED),
                )
                .group_by(Purchase.supplier_id)
            )
        ).all()
        last_po_map = {r[0]: r[1] for r in po_rows}

    items: list[SupplierResponse] = []
    for s in rows:
        gross = received_map.get(s.id, Decimal("0.00"))
        cred = credit_map.get(s.id, Decimal("0.00"))
        paid = payment_map.get(s.id, Decimal("0.00"))
        outstanding = max(Decimal("0.00"), gross - cred - paid).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        resp = SupplierResponse.model_validate(s)
        resp.outstanding_payable = outstanding
        resp.last_purchase_date = last_po_map.get(s.id)
        items.append(resp)

    return PaginatedResponse[SupplierResponse](
        items=items,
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
    supplier.archived_at = datetime.now(UTC) if payload.status == EntityStatus.ARCHIVED else None

    await record_audit_event(
        db,
        event_type=(
            "SUPPLIER_ARCHIVED" if payload.status == EntityStatus.ARCHIVED else "SUPPLIER_ACTIVATED"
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
