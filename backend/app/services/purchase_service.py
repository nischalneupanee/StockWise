import hashlib
import json
import math
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.models.business import BusinessSetting
from app.models.idempotency import IdempotencyRecord
from app.models.product import Product
from app.models.purchase import (
    Purchase,
    PurchaseItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseStatus,
)
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.purchase import (
    PurchaseCancellationRequest,
    PurchaseCreateRequest,
    PurchaseItemCreateRequest,
    PurchaseItemResponse,
    PurchaseListItemResponse,
    PurchaseReceiptCreateRequest,
    PurchaseReceiptItemResponse,
    PurchaseReceiptResponse,
    PurchaseResponse,
    PurchaseSummaryResponse,
    PurchaseUpdateRequest,
)
from app.services import inventory_service
from app.services.audit_service import record_audit_event

_PURCHASE_SORT_COLUMNS = {
    "order_date": Purchase.order_date,
    "expected_delivery_date": Purchase.expected_delivery_date,
    "created_at": Purchase.created_at,
    "grand_total": Purchase.grand_total,
    "purchase_number": Purchase.purchase_number,
}


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _to_purchase_item_response(item: PurchaseItem) -> PurchaseItemResponse:
    return PurchaseItemResponse(
        id=item.id,
        product_id=item.product_id,
        product_name_snapshot=item.product_name_snapshot,
        sku_snapshot=item.sku_snapshot,
        ordered_quantity=item.ordered_quantity,
        received_quantity=item.received_quantity,
        outstanding_quantity=item.ordered_quantity - item.received_quantity,
        unit_cost=item.unit_cost,
        line_subtotal=item.line_subtotal,
        line_total=item.line_total,
    )


def _to_purchase_response(purchase: Purchase) -> PurchaseResponse:
    return PurchaseResponse(
        id=purchase.id,
        business_id=purchase.business_id,
        supplier_id=purchase.supplier_id,
        supplier_name=purchase.supplier.name if purchase.supplier else None,
        purchase_number=purchase.purchase_number,
        status=PurchaseStatus(purchase.status),
        order_date=purchase.order_date,
        expected_delivery_date=purchase.expected_delivery_date,
        subtotal=purchase.subtotal,
        discount_amount=purchase.discount_amount,
        tax_amount=purchase.tax_amount,
        grand_total=purchase.grand_total,
        notes=purchase.notes,
        created_by=purchase.created_by,
        ordered_by=purchase.ordered_by,
        cancelled_by=purchase.cancelled_by,
        ordered_at=purchase.ordered_at,
        received_at=purchase.received_at,
        cancelled_at=purchase.cancelled_at,
        cancellation_reason=purchase.cancellation_reason,
        created_at=purchase.created_at,
        updated_at=purchase.updated_at,
        items=[_to_purchase_item_response(i) for i in purchase.items],
    )


def _to_receipt_response(
    receipt: PurchaseReceipt,
    purchase_number: str | None = None,
) -> PurchaseReceiptResponse:
    return PurchaseReceiptResponse(
        id=receipt.id,
        business_id=receipt.business_id,
        purchase_id=receipt.purchase_id,
        purchase_number=purchase_number
        or (receipt.purchase.purchase_number if receipt.purchase else None),
        receipt_number=receipt.receipt_number,
        received_date=receipt.received_date,
        received_by=receipt.received_by,
        supplier_delivery_ref=receipt.supplier_delivery_ref,
        notes=receipt.notes,
        total_received_value=receipt.total_received_value,
        created_at=receipt.created_at,
        items=[
            PurchaseReceiptItemResponse(
                id=ri.id,
                purchase_item_id=ri.purchase_item_id,
                product_id=ri.product_id,
                sku_snapshot=ri.purchase_item.sku_snapshot if ri.purchase_item else None,
                product_name_snapshot=(
                    ri.purchase_item.product_name_snapshot if ri.purchase_item else None
                ),
                received_quantity=ri.received_quantity,
                actual_unit_cost=ri.actual_unit_cost,
                line_total=ri.line_total,
            )
            for ri in receipt.items
        ],
    )


async def _next_sequence_number(
    db: AsyncSession, business_id: uuid.UUID, *, prefix: str, ref_date: date, field: str
) -> str:
    settings_row = (
        await db.execute(
            select(BusinessSetting)
            .where(BusinessSetting.business_id == business_id)
            .with_for_update()
        )
    ).scalar_one()
    seq = getattr(settings_row, field)
    setattr(settings_row, field, seq + 1)
    return f"{prefix}-{ref_date.year}-{seq:06d}"


async def _validate_active_supplier(
    db: AsyncSession, business_id: uuid.UUID, supplier_id: uuid.UUID
) -> Supplier:
    supplier = (
        await db.execute(
            select(Supplier).where(
                Supplier.id == supplier_id, Supplier.business_id == business_id
            )
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")
    if supplier.status != str(EntityStatus.ACTIVE):
        raise StockWiseError(
            message="Cannot create or order a purchase for an archived supplier.",
            code="SUPPLIER_ARCHIVED",
            status_code=400,
        )
    return supplier


async def _validate_and_build_items(
    db: AsyncSession,
    business_id: uuid.UUID,
    item_requests: list[PurchaseItemCreateRequest],
) -> tuple[list[PurchaseItem], Decimal]:
    seen_products: set[uuid.UUID] = set()
    product_ids: list[uuid.UUID] = []
    for item in item_requests:
        if item.product_id in seen_products:
            raise StockWiseError(
                message="Duplicate product lines are not permitted in a purchase order.",
                code="DUPLICATE_PRODUCT_IN_PURCHASE",
                status_code=400,
            )
        seen_products.add(item.product_id)
        product_ids.append(item.product_id)

    products = (
        await db.execute(
            select(Product).where(
                Product.id.in_(product_ids),
                Product.business_id == business_id,
            )
        )
    ).scalars().all()
    products_by_id = {p.id: p for p in products}

    built_items: list[PurchaseItem] = []
    subtotal = Decimal("0.00")

    for req in item_requests:
        product = products_by_id.get(req.product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{req.product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        if product.status != str(EntityStatus.ACTIVE):
            raise StockWiseError(
                message=f"Product '{product.sku}' is archived and cannot be purchased.",
                code="PRODUCT_ARCHIVED",
                status_code=400,
            )

        unit_cost = _money(req.unit_cost)
        line_subtotal = _money(Decimal(req.ordered_quantity) * unit_cost)
        subtotal += line_subtotal

        built_items.append(
            PurchaseItem(
                business_id=business_id,
                product_id=product.id,
                product_name_snapshot=product.name,
                sku_snapshot=product.sku,
                ordered_quantity=req.ordered_quantity,
                received_quantity=0,
                unit_cost=unit_cost,
                line_subtotal=line_subtotal,
                line_total=line_subtotal,
            )
        )

    return built_items, _money(subtotal)


def _compute_totals(
    subtotal: Decimal, discount_amount: Decimal, tax_amount: Decimal
) -> Decimal:
    if discount_amount > subtotal:
        raise StockWiseError(
            message="Discount amount cannot exceed purchase subtotal.",
            code="INVALID_DISCOUNT",
            status_code=400,
        )
    return _money(subtotal - discount_amount + tax_amount)


async def create_purchase(
    db: AsyncSession,
    actor: User,
    payload: PurchaseCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PurchaseResponse:
    supplier = await _validate_active_supplier(db, actor.business_id, payload.supplier_id)
    built_items, subtotal = await _validate_and_build_items(
        db, actor.business_id, payload.items
    )
    discount = _money(payload.discount_amount)
    tax = _money(payload.tax_amount)
    grand_total = _compute_totals(subtotal, discount, tax)

    po_number = await _next_sequence_number(
        db,
        actor.business_id,
        prefix="PO",
        ref_date=payload.order_date,
        field="next_purchase_seq",
    )

    purchase = Purchase(
        business_id=actor.business_id,
        supplier_id=supplier.id,
        created_by=actor.id,
        purchase_number=po_number,
        status=str(PurchaseStatus.DRAFT),
        order_date=payload.order_date,
        expected_delivery_date=payload.expected_delivery_date,
        subtotal=subtotal,
        discount_amount=discount,
        tax_amount=tax,
        grand_total=grand_total,
        notes=payload.notes,
        items=built_items,
    )
    db.add(purchase)
    await db.flush()
    purchase.supplier = supplier

    await record_audit_event(
        db,
        event_type="PURCHASE_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="purchase",
        entity_id=purchase.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "purchase_number": po_number,
            "supplier_id": str(supplier.id),
            "grand_total": str(grand_total),
        },
    )
    await db.commit()
    return await get_purchase(db, actor.business_id, purchase.id)


async def get_purchase(
    db: AsyncSession, business_id: uuid.UUID, purchase_id: uuid.UUID
) -> PurchaseResponse:
    stmt = (
        select(Purchase)
        .options(selectinload(Purchase.supplier), selectinload(Purchase.items))
        .where(Purchase.id == purchase_id, Purchase.business_id == business_id)
    )
    purchase = (await db.execute(stmt)).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    return _to_purchase_response(purchase)


async def list_purchases(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    supplier_id: uuid.UUID | None = None,
    status_filter: PurchaseStatus | None = None,
    purchase_number: str | None = None,
    order_date_from: date | None = None,
    order_date_to: date | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> PaginatedResponse[PurchaseListItemResponse]:
    filters = [Purchase.business_id == business_id]
    if supplier_id is not None:
        filters.append(Purchase.supplier_id == supplier_id)
    if status_filter is not None:
        filters.append(Purchase.status == str(status_filter))
    if purchase_number:
        filters.append(Purchase.purchase_number.ilike(f"%{purchase_number.strip()}%"))
    if order_date_from is not None:
        filters.append(Purchase.order_date >= order_date_from)
    if order_date_to is not None:
        filters.append(Purchase.order_date <= order_date_to)

    total = int(
        (await db.execute(select(func.count(Purchase.id)).where(*filters))).scalar_one()
    )
    sort_col = _PURCHASE_SORT_COLUMNS.get(sort_by, Purchase.created_at)
    order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()

    stmt = (
        select(Purchase)
        .options(selectinload(Purchase.supplier))
        .where(*filters)
        .order_by(order_expr)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    items = [
        PurchaseListItemResponse(
            id=p.id,
            business_id=p.business_id,
            supplier_id=p.supplier_id,
            supplier_name=p.supplier.name if p.supplier else None,
            purchase_number=p.purchase_number,
            status=PurchaseStatus(p.status),
            order_date=p.order_date,
            expected_delivery_date=p.expected_delivery_date,
            grand_total=p.grand_total,
            created_at=p.created_at,
        )
        for p in rows
    ]
    return PaginatedResponse[PurchaseListItemResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def update_draft_purchase(
    db: AsyncSession,
    actor: User,
    purchase_id: uuid.UUID,
    payload: PurchaseUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PurchaseResponse:
    stmt = (
        select(Purchase)
        .options(selectinload(Purchase.items))
        .where(Purchase.id == purchase_id, Purchase.business_id == actor.business_id)
        .with_for_update()
    )
    purchase = (await db.execute(stmt)).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    if purchase.status != str(PurchaseStatus.DRAFT):
        raise ConflictError(
            message="Only DRAFT purchase orders can be edited.",
            code="PURCHASE_INVALID_STATUS",
        )

    if payload.supplier_id is not None:
        await _validate_active_supplier(db, actor.business_id, payload.supplier_id)
        purchase.supplier_id = payload.supplier_id
    if payload.order_date is not None:
        purchase.order_date = payload.order_date
    if payload.expected_delivery_date is not None:
        purchase.expected_delivery_date = payload.expected_delivery_date
    if payload.notes is not None:
        purchase.notes = payload.notes

    if payload.items is not None:
        new_items, new_subtotal = await _validate_and_build_items(
            db, actor.business_id, payload.items
        )
        purchase.items.clear()
        await db.flush()
        purchase.items.extend(new_items)
        purchase.subtotal = new_subtotal

    discount = (
        _money(payload.discount_amount)
        if payload.discount_amount is not None
        else purchase.discount_amount
    )
    tax = _money(payload.tax_amount) if payload.tax_amount is not None else purchase.tax_amount
    purchase.discount_amount = discount
    purchase.tax_amount = tax
    purchase.grand_total = _compute_totals(purchase.subtotal, discount, tax)

    await record_audit_event(
        db,
        event_type="PURCHASE_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="purchase",
        entity_id=purchase.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"purchase_number": purchase.purchase_number},
    )
    await db.commit()
    return await get_purchase(db, actor.business_id, purchase.id)


async def order_purchase(
    db: AsyncSession,
    actor: User,
    purchase_id: uuid.UUID,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PurchaseResponse:
    stmt = (
        select(Purchase)
        .options(selectinload(Purchase.items))
        .where(Purchase.id == purchase_id, Purchase.business_id == actor.business_id)
        .with_for_update()
    )
    purchase = (await db.execute(stmt)).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    if purchase.status != str(PurchaseStatus.DRAFT):
        raise ConflictError(
            message=f"Cannot order purchase in status '{purchase.status}'.",
            code="PURCHASE_INVALID_STATUS",
        )
    if not purchase.items:
        raise StockWiseError(
            message="Cannot order a purchase with no line items.",
            code="EMPTY_PURCHASE_ORDER",
            status_code=400,
        )

    await _validate_active_supplier(db, actor.business_id, purchase.supplier_id)
    product_ids = [item.product_id for item in purchase.items]
    products = (
        await db.execute(
            select(Product).where(
                Product.id.in_(product_ids),
                Product.business_id == actor.business_id,
            )
        )
    ).scalars().all()
    if len(products) != len(product_ids) or any(
        p.status != str(EntityStatus.ACTIVE) for p in products
    ):
        raise StockWiseError(
            message="One or more products in this purchase order are inactive or archived.",
            code="PRODUCT_ARCHIVED",
            status_code=400,
        )

    purchase.status = str(PurchaseStatus.ORDERED)
    purchase.ordered_by = actor.id
    purchase.ordered_at = datetime.now(UTC)

    await record_audit_event(
        db,
        event_type="PURCHASE_ORDERED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="purchase",
        entity_id=purchase.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"purchase_number": purchase.purchase_number},
    )
    await db.commit()
    return await get_purchase(db, actor.business_id, purchase.id)


def _hash_receipt_payload(
    purchase_id: uuid.UUID, payload: PurchaseReceiptCreateRequest
) -> str:
    canonical = json.dumps(
        {
            "purchase_id": str(purchase_id),
            "received_date": payload.received_date.isoformat(),
            "supplier_delivery_ref": payload.supplier_delivery_ref,
            "notes": payload.notes,
            "items": sorted(
                [
                    {
                        "purchase_item_id": str(i.purchase_item_id),
                        "received_quantity": i.received_quantity,
                        "actual_unit_cost": (
                            str(_money(i.actual_unit_cost))
                            if i.actual_unit_cost is not None
                            else None
                        ),
                    }
                    for i in payload.items
                ],
                key=lambda x: x["purchase_item_id"],
            ),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def receive_purchase(
    db: AsyncSession,
    actor: User,
    purchase_id: uuid.UUID,
    payload: PurchaseReceiptCreateRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PurchaseReceiptResponse:
    if not idempotency_key or not idempotency_key.strip():
        raise StockWiseError(
            message="Idempotency-Key header is required for goods receiving.",
            code="MISSING_IDEMPOTENCY_KEY",
            status_code=400,
        )
    effective_key = idempotency_key.strip()
    endpoint_key = f"POST /purchases/{purchase_id}/receipts"
    request_hash = _hash_receipt_payload(purchase_id, payload)

    existing_idem = (
        await db.execute(
            select(IdempotencyRecord)
            .where(
                IdempotencyRecord.business_id == actor.business_id,
                IdempotencyRecord.endpoint == endpoint_key,
                IdempotencyRecord.idempotency_key == effective_key,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing_idem is not None:
        if existing_idem.request_hash != request_hash:
            raise ConflictError(
                message="Idempotency key was already used with a different receipt payload.",
                code="IDEMPOTENCY_KEY_CONFLICT",
            )
        return PurchaseReceiptResponse.model_validate(existing_idem.response_body)

    purchase = (
        await db.execute(
            select(Purchase)
            .where(Purchase.id == purchase_id, Purchase.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")

    if purchase.status == str(PurchaseStatus.CANCELLED):
        raise ConflictError(
            message="Cannot receive goods for a cancelled purchase order.",
            code="PURCHASE_CANCELLED",
        )
    if purchase.status == str(PurchaseStatus.RECEIVED):
        raise ConflictError(
            message="Purchase order is already fully received.",
            code="PURCHASE_ALREADY_RECEIVED",
        )
    if purchase.status not in {
        str(PurchaseStatus.ORDERED),
        str(PurchaseStatus.PARTIALLY_RECEIVED),
    }:
        raise ConflictError(
            message=f"Cannot receive goods for purchase in status '{purchase.status}'.",
            code="PURCHASE_INVALID_STATUS",
        )

    # Lock all PurchaseItems for this purchase in deterministic ID order
    locked_items = (
        await db.execute(
            select(PurchaseItem)
            .where(PurchaseItem.purchase_id == purchase.id)
            .order_by(PurchaseItem.id.asc())
            .with_for_update()
        )
    ).scalars().all()
    items_by_id = {item.id: item for item in locked_items}

    seen_item_ids: set[uuid.UUID] = set()
    receipt_lines_data: list[tuple[PurchaseItem, int, Decimal]] = []
    total_receipt_value = Decimal("0.00")

    for req_item in payload.items:
        if req_item.purchase_item_id in seen_item_ids:
            raise StockWiseError(
                message="Duplicate purchase item in receipt request.",
                code="DUPLICATE_RECEIPT_ITEM",
                status_code=400,
            )
        seen_item_ids.add(req_item.purchase_item_id)

        p_item = items_by_id.get(req_item.purchase_item_id)
        if p_item is None:
            raise StockWiseError(
                message=f"Purchase item '{req_item.purchase_item_id}' does not belong to this purchase.",
                code="INVALID_PURCHASE_ITEM",
                status_code=400,
            )

        remaining = p_item.ordered_quantity - p_item.received_quantity
        if req_item.received_quantity > remaining:
            raise ConflictError(
                message=(
                    f"Received quantity ({req_item.received_quantity}) exceeds "
                    f"outstanding quantity ({remaining}) for SKU '{p_item.sku_snapshot}'."
                ),
                code="PURCHASE_QUANTITY_EXCEEDED",
                details={
                    "sku": p_item.sku_snapshot,
                    "outstanding": remaining,
                    "requested": req_item.received_quantity,
                },
            )

        actual_cost = (
            _money(req_item.actual_unit_cost)
            if req_item.actual_unit_cost is not None
            else p_item.unit_cost
        )
        line_val = _money(Decimal(req_item.received_quantity) * actual_cost)
        total_receipt_value += line_val
        receipt_lines_data.append((p_item, req_item.received_quantity, actual_cost))

    receipt_number = await _next_sequence_number(
        db,
        actor.business_id,
        prefix="REC",
        ref_date=payload.received_date,
        field="next_receipt_seq",
    )

    receipt = PurchaseReceipt(
        business_id=actor.business_id,
        purchase_id=purchase.id,
        receipt_number=receipt_number,
        received_date=payload.received_date,
        received_by=actor.id,
        supplier_delivery_ref=payload.supplier_delivery_ref,
        notes=payload.notes,
        total_received_value=_money(total_receipt_value),
    )
    db.add(receipt)
    await db.flush()

    inventory_payload: list[tuple[uuid.UUID, int, Decimal]] = []
    for p_item, qty_recv, actual_cost in receipt_lines_data:
        p_item.received_quantity += qty_recv
        r_item = PurchaseReceiptItem(
            receipt_id=receipt.id,
            purchase_id=purchase.id,
            purchase_item_id=p_item.id,
            product_id=p_item.product_id,
            received_quantity=qty_recv,
            actual_unit_cost=actual_cost,
            line_total=_money(Decimal(qty_recv) * actual_cost),
        )
        r_item.purchase_item = p_item
        db.add(r_item)
        receipt.items.append(r_item)
        inventory_payload.append((p_item.product_id, qty_recv, actual_cost))

    await inventory_service.receive_purchase_items(
        db,
        actor,
        receipt_id=receipt.id,
        reason=f"Purchase receipt {receipt_number} for {purchase.purchase_number}",
        items=inventory_payload,
        idempotency_key=effective_key,
    )

    all_received = all(i.received_quantity == i.ordered_quantity for i in locked_items)
    if all_received:
        purchase.status = str(PurchaseStatus.RECEIVED)
        purchase.received_at = datetime.now(UTC)
        audit_event = "PURCHASE_RECEIVED"
    else:
        purchase.status = str(PurchaseStatus.PARTIALLY_RECEIVED)
        audit_event = "PURCHASE_PARTIALLY_RECEIVED"

    await record_audit_event(
        db,
        event_type=audit_event,
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="purchase_receipt",
        entity_id=receipt.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "purchase_id": str(purchase.id),
            "purchase_number": purchase.purchase_number,
            "receipt_number": receipt_number,
            "total_received_value": str(receipt.total_received_value),
            "items": [
                {
                    "product_id": str(p_item.product_id),
                    "received_quantity": qty_recv,
                }
                for p_item, qty_recv, _ in receipt_lines_data
            ],
        },
    )

    response_obj = _to_receipt_response(receipt, purchase_number=purchase.purchase_number)
    db.add(
        IdempotencyRecord(
            business_id=actor.business_id,
            idempotency_key=effective_key,
            endpoint=endpoint_key,
            request_hash=request_hash,
            response_status=201,
            response_body=jsonable_encoder(response_obj),
        )
    )

    await db.commit()
    return response_obj


async def cancel_purchase(
    db: AsyncSession,
    actor: User,
    purchase_id: uuid.UUID,
    payload: PurchaseCancellationRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PurchaseResponse:
    purchase = (
        await db.execute(
            select(Purchase)
            .where(Purchase.id == purchase_id, Purchase.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    if purchase.status == str(PurchaseStatus.CANCELLED):
        raise ConflictError(
            message="Purchase order is already cancelled.",
            code="PURCHASE_CANCELLED",
        )
    if purchase.status == str(PurchaseStatus.RECEIVED):
        raise ConflictError(
            message="Fully received purchase orders cannot be cancelled.",
            code="PURCHASE_ALREADY_RECEIVED",
        )

    previous_status = purchase.status
    purchase.status = str(PurchaseStatus.CANCELLED)
    purchase.cancelled_by = actor.id
    purchase.cancelled_at = datetime.now(UTC)
    purchase.cancellation_reason = payload.reason.strip()

    await record_audit_event(
        db,
        event_type="PURCHASE_CANCELLED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="purchase",
        entity_id=purchase.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "purchase_number": purchase.purchase_number,
            "previous_status": previous_status,
            "reason": purchase.cancellation_reason,
        },
    )
    await db.commit()
    return await get_purchase(db, actor.business_id, purchase.id)


async def list_purchase_receipts(
    db: AsyncSession, business_id: uuid.UUID, purchase_id: uuid.UUID
) -> list[PurchaseReceiptResponse]:
    purchase = (
        await db.execute(
            select(Purchase).where(
                Purchase.id == purchase_id, Purchase.business_id == business_id
            )
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")

    stmt = (
        select(PurchaseReceipt)
        .options(
            selectinload(PurchaseReceipt.items).selectinload(
                PurchaseReceiptItem.purchase_item
            )
        )
        .where(
            PurchaseReceipt.purchase_id == purchase_id,
            PurchaseReceipt.business_id == business_id,
        )
        .order_by(PurchaseReceipt.created_at.desc())
    )
    receipts = (await db.execute(stmt)).scalars().all()
    return [
        _to_receipt_response(r, purchase_number=purchase.purchase_number)
        for r in receipts
    ]


async def get_purchase_receipt(
    db: AsyncSession,
    business_id: uuid.UUID,
    purchase_id: uuid.UUID,
    receipt_id: uuid.UUID,
) -> PurchaseReceiptResponse:
    stmt = (
        select(PurchaseReceipt)
        .options(
            selectinload(PurchaseReceipt.purchase),
            selectinload(PurchaseReceipt.items).selectinload(
                PurchaseReceiptItem.purchase_item
            ),
        )
        .where(
            PurchaseReceipt.id == receipt_id,
            PurchaseReceipt.purchase_id == purchase_id,
            PurchaseReceipt.business_id == business_id,
        )
    )
    receipt = (await db.execute(stmt)).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError(
            message="Purchase receipt not found.", code="RECEIPT_NOT_FOUND"
        )
    return _to_receipt_response(receipt)


async def get_purchase_summary(
    db: AsyncSession, business_id: uuid.UUID
) -> PurchaseSummaryResponse:
    counts_row = (
        await db.execute(
            select(
                func.count(Purchase.id),
                func.coalesce(
                    func.sum(
                        case((Purchase.status == str(PurchaseStatus.DRAFT), 1), else_=0)
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case((Purchase.status == str(PurchaseStatus.ORDERED), 1), else_=0)
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                Purchase.status == str(PurchaseStatus.PARTIALLY_RECEIVED),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case((Purchase.status == str(PurchaseStatus.RECEIVED), 1), else_=0)
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case((Purchase.status == str(PurchaseStatus.CANCELLED), 1), else_=0)
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                Purchase.status != str(PurchaseStatus.CANCELLED),
                                Purchase.grand_total,
                            ),
                            else_=Decimal("0.00"),
                        )
                    ),
                    Decimal("0.00"),
                ),
            ).where(Purchase.business_id == business_id)
        )
    ).one()

    total_received_value = Decimal(
        (
            await db.execute(
                select(
                    func.coalesce(func.sum(PurchaseReceipt.total_received_value), Decimal("0.00"))
                ).where(PurchaseReceipt.business_id == business_id)
            )
        ).scalar_one()
    )

    outstanding_qty = int(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            PurchaseItem.ordered_quantity - PurchaseItem.received_quantity
                        ),
                        0,
                    )
                )
                .join(Purchase, PurchaseItem.purchase_id == Purchase.id)
                .where(
                    Purchase.business_id == business_id,
                    Purchase.status.in_(
                        [
                            str(PurchaseStatus.ORDERED),
                            str(PurchaseStatus.PARTIALLY_RECEIVED),
                        ]
                    ),
                )
            )
        ).scalar_one()
    )

    return PurchaseSummaryResponse(
        total_purchases=int(counts_row[0]),
        draft_count=int(counts_row[1]),
        ordered_count=int(counts_row[2]),
        partially_received_count=int(counts_row[3]),
        received_count=int(counts_row[4]),
        cancelled_count=int(counts_row[5]),
        total_ordered_value=_money(Decimal(counts_row[6])),
        total_received_value=_money(total_received_value),
        outstanding_quantity=outstanding_qty,
    )
