import hashlib
import json
import math
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.models.idempotency import IdempotencyRecord
from app.models.inventory import InventoryMovement, MovementType
from app.models.product import Product
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    AdjustmentMode,
    InventoryMovementResponse,
    InventoryOverviewItem,
    InventorySummaryResponse,
    StockAdjustmentRequest,
    StockAdjustmentResponse,
)
from app.services import notification_service
from app.services.audit_service import record_audit_event


def compute_stock_status(current_stock: int, min_stock_threshold: int) -> str:
    if current_stock == 0:
        return "out_of_stock"
    if current_stock <= min_stock_threshold:
        return "low_stock"
    return "in_stock"


def _hash_payload(payload: StockAdjustmentRequest) -> str:
    canonical = json.dumps(
        {
            "product_id": str(payload.product_id),
            "mode": str(payload.mode),
            "quantity": payload.quantity,
            "reason": payload.reason.strip(),
            "reference": payload.reference,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _to_movement_response(movement: InventoryMovement) -> InventoryMovementResponse:
    return InventoryMovementResponse(
        id=movement.id,
        business_id=movement.business_id,
        product_id=movement.product_id,
        product_name=movement.product.name if movement.product else None,
        product_sku=movement.product.sku if movement.product else None,
        movement_type=movement.movement_type,
        quantity_change=movement.quantity_change,
        previous_quantity=movement.previous_quantity,
        new_quantity=movement.new_quantity,
        unit_cost_snapshot=movement.unit_cost_snapshot,
        reference_type=movement.reference_type,
        reference_id=movement.reference_id,
        reason=movement.reason,
        actor_id=movement.actor_id,
        idempotency_key=movement.idempotency_key,
        created_at=movement.created_at,
    )


async def record_opening_stock(
    db: AsyncSession,
    actor: User,
    product: Product,
    quantity: int,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> InventoryMovement:
    """Record initial opening stock on a newly created product inside the same transaction."""
    if quantity <= 0:
        raise StockWiseError(
            message="Opening stock quantity must be positive.",
            code="INVALID_QUANTITY",
            status_code=400,
        )

    previous_qty = product.current_stock
    new_qty = previous_qty + quantity
    product.current_stock = new_qty

    movement = InventoryMovement(
        business_id=actor.business_id,
        product_id=product.id,
        movement_type=str(MovementType.OPENING_STOCK),
        quantity_change=quantity,
        previous_quantity=previous_qty,
        new_quantity=new_qty,
        unit_cost_snapshot=product.purchase_price,
        reference_type="product_creation",
        reference_id=product.id,
        reason="Opening stock initialization",
        actor_id=actor.id,
    )
    db.add(movement)
    await db.flush()

    await record_audit_event(
        db,
        event_type="OPENING_STOCK_RECORDED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "sku": product.sku,
            "previous_quantity": previous_qty,
            "new_quantity": new_qty,
            "movement_type": str(MovementType.OPENING_STOCK),
        },
    )
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=[(product, previous_qty, new_qty)],
    )
    return movement


async def adjust_stock(
    db: AsyncSession,
    actor: User,
    payload: StockAdjustmentRequest,
    *,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> StockAdjustmentResponse:
    """Atomically adjust product stock with FOR UPDATE row locking and optional idempotency."""
    endpoint_key = "POST /inventory/adjustments"
    effective_key = idempotency_key or payload.idempotency_key
    request_hash = _hash_payload(payload) if effective_key else None

    if effective_key:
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
                    message="Idempotency key was already used with a different payload.",
                    code="IDEMPOTENCY_KEY_CONFLICT",
                )
            return StockAdjustmentResponse.model_validate(existing_idem.response_body)

    # Lock the product row to serialize concurrent stock modifications
    product = (
        await db.execute(
            select(Product)
            .where(
                Product.id == payload.product_id,
                Product.business_id == actor.business_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if product is None:
        raise NotFoundError(message="Product not found.", code="PRODUCT_NOT_FOUND")
    if product.status == str(EntityStatus.ARCHIVED):
        raise StockWiseError(
            message="Cannot adjust stock for an archived product.",
            code="PRODUCT_ARCHIVED",
            status_code=400,
        )

    previous_qty = product.current_stock
    if payload.mode == AdjustmentMode.INCREASE:
        delta = payload.quantity
        new_qty = previous_qty + delta
        movement_type = MovementType.ADJUSTMENT_IN
        audit_event = "STOCK_INCREASED"
    elif payload.mode == AdjustmentMode.DECREASE:
        delta = -payload.quantity
        new_qty = previous_qty + delta
        movement_type = MovementType.ADJUSTMENT_OUT
        audit_event = "STOCK_DECREASED"
    else:  # AdjustmentMode.SET
        delta = payload.quantity - previous_qty
        if delta == 0:
            raise StockWiseError(
                message="Target quantity equals current stock; no adjustment needed.",
                code="NO_STOCK_CHANGE",
                status_code=400,
            )
        new_qty = payload.quantity
        movement_type = MovementType.ADJUSTMENT_IN if delta > 0 else MovementType.ADJUSTMENT_OUT
        audit_event = "STOCK_ADJUSTED"

    if new_qty < 0:
        raise ConflictError(
            message=(
                f"Insufficient stock for SKU '{product.sku}'. "
                f"Available: {previous_qty}, Requested decrease: {abs(delta)}."
            ),
            code="INSUFFICIENT_STOCK",
            details={"available": previous_qty, "requested_decrease": abs(delta)},
        )

    product.current_stock = new_qty

    movement = InventoryMovement(
        business_id=actor.business_id,
        product_id=product.id,
        movement_type=str(movement_type),
        quantity_change=delta,
        previous_quantity=previous_qty,
        new_quantity=new_qty,
        unit_cost_snapshot=product.purchase_price,
        reference_type="manual_adjustment",
        reason=payload.reason.strip(),
        actor_id=actor.id,
        idempotency_key=effective_key,
    )
    db.add(movement)
    await db.flush()
    movement.product = product

    await record_audit_event(
        db,
        event_type=audit_event,
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "sku": product.sku,
            "mode": str(payload.mode),
            "previous_quantity": previous_qty,
            "new_quantity": new_qty,
            "quantity_change": delta,
            "movement_type": str(movement_type),
            "reason": payload.reason.strip(),
        },
    )

    response_obj = StockAdjustmentResponse(
        product_id=product.id,
        sku=product.sku,
        previous_quantity=previous_qty,
        new_quantity=new_qty,
        quantity_change=delta,
        movement=_to_movement_response(movement),
    )

    if effective_key and request_hash is not None:
        db.add(
            IdempotencyRecord(
                business_id=actor.business_id,
                idempotency_key=effective_key,
                endpoint=endpoint_key,
                request_hash=request_hash,
                response_status=200,
                response_body=jsonable_encoder(response_obj),
            )
        )

    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=[(product, previous_qty, new_qty)],
    )
    await db.commit()
    return response_obj


async def receive_purchase_items(
    db: AsyncSession,
    actor: User,
    *,
    receipt_id: uuid.UUID,
    reason: str,
    items: list[tuple[uuid.UUID, int, Decimal]],
    idempotency_key: str | None = None,
) -> list[InventoryMovement]:
    """Atomically receive purchased stock, update weighted-average cost, and log movements.

    Caller owns the outer database transaction and must not expect this helper to commit.
    """
    if not items:
        return []

    sorted_items = sorted(items, key=lambda entry: entry[0])
    product_ids = [entry[0] for entry in sorted_items]

    locked_rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.id.in_(product_ids),
                    Product.business_id == actor.business_id,
                )
                .order_by(Product.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in locked_rows}

    movements: list[InventoryMovement] = []
    for product_id, qty_received, actual_unit_cost in sorted_items:
        product = products_by_id.get(product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        if qty_received <= 0:
            raise StockWiseError(
                message="Received quantity must be positive.",
                code="INVALID_QUANTITY",
                status_code=400,
            )

        existing_stock = product.current_stock
        new_stock = existing_stock + qty_received

        if existing_stock == 0:
            new_avg_cost = actual_unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            total_value = (Decimal(existing_stock) * product.purchase_price) + (
                Decimal(qty_received) * actual_unit_cost
            )
            new_avg_cost = (total_value / Decimal(new_stock)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        product.purchase_price = new_avg_cost
        product.current_stock = new_stock

        movement = InventoryMovement(
            business_id=actor.business_id,
            product_id=product.id,
            movement_type=str(MovementType.PURCHASE_RECEIPT),
            quantity_change=qty_received,
            previous_quantity=existing_stock,
            new_quantity=new_stock,
            unit_cost_snapshot=actual_unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            reference_type="purchase_receipt",
            reference_id=receipt_id,
            reason=reason,
            actor_id=actor.id,
            idempotency_key=idempotency_key,
        )
        db.add(movement)
        movements.append(movement)

    await db.flush()
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=[
            (products_by_id[m.product_id], m.previous_quantity, m.new_quantity) for m in movements
        ],
    )
    return movements


async def deduct_stock_for_sale(
    db: AsyncSession,
    actor: User,
    *,
    sale_id: uuid.UUID,
    reason: str,
    items: list[tuple[uuid.UUID, int]],
    idempotency_key: str | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Atomically lock products in ascending ID order, verify stock, deduct, and log SALE movements.

    Returns a mapping of product_id -> unit_cost_snapshot (product.purchase_price at sale time).
    Caller owns the outer transaction.
    """
    if not items:
        return {}

    sorted_items = sorted(items, key=lambda entry: entry[0])
    product_ids = [entry[0] for entry in sorted_items]

    locked_rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.id.in_(product_ids),
                    Product.business_id == actor.business_id,
                )
                .order_by(Product.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in locked_rows}

    cost_snapshots: dict[uuid.UUID, Decimal] = {}
    for product_id, qty in sorted_items:
        product = products_by_id.get(product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        if product.status != str(EntityStatus.ACTIVE):
            raise StockWiseError(
                message=f"Product '{product.sku}' is archived and cannot be sold.",
                code="PRODUCT_ARCHIVED",
                status_code=400,
            )
        if qty <= 0:
            raise StockWiseError(
                message="Sale quantity must be positive.",
                code="INVALID_QUANTITY",
                status_code=400,
            )
        if product.current_stock < qty:
            raise ConflictError(
                message=(
                    f"Insufficient stock for SKU '{product.sku}'. "
                    f"Available: {product.current_stock}, Requested: {qty}."
                ),
                code="INSUFFICIENT_STOCK",
                details={
                    "product_id": str(product.id),
                    "sku": product.sku,
                    "available": product.current_stock,
                    "requested": qty,
                },
            )

    sale_transitions: list[tuple[Product, int, int]] = []
    for product_id, qty in sorted_items:
        product = products_by_id[product_id]
        prev_qty = product.current_stock
        new_qty = prev_qty - qty
        unit_cost = product.purchase_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        product.current_stock = new_qty
        cost_snapshots[product.id] = unit_cost
        sale_transitions.append((product, prev_qty, new_qty))

        db.add(
            InventoryMovement(
                business_id=actor.business_id,
                product_id=product.id,
                movement_type=str(MovementType.SALE),
                quantity_change=-qty,
                previous_quantity=prev_qty,
                new_quantity=new_qty,
                unit_cost_snapshot=unit_cost,
                reference_type="sale",
                reference_id=sale_id,
                reason=reason,
                actor_id=actor.id,
                idempotency_key=idempotency_key,
            )
        )

    await db.flush()
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=sale_transitions,
    )
    return cost_snapshots


async def restore_stock_for_sale_reversal(
    db: AsyncSession,
    actor: User,
    *,
    sale_id: uuid.UUID,
    reason: str,
    items: list[tuple[uuid.UUID, int, Decimal]],
    idempotency_key: str | None = None,
) -> list[InventoryMovement]:
    """Atomically restore stock for a cancelled sale (SALE_REVERSAL)."""
    if not items:
        return []

    sorted_items = sorted(items, key=lambda entry: entry[0])
    product_ids = [entry[0] for entry in sorted_items]

    locked_rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.id.in_(product_ids),
                    Product.business_id == actor.business_id,
                )
                .order_by(Product.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in locked_rows}

    movements: list[InventoryMovement] = []
    for product_id, qty, unit_cost_snapshot in sorted_items:
        product = products_by_id.get(product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        prev_qty = product.current_stock
        new_qty = prev_qty + qty
        product.current_stock = new_qty

        mov = InventoryMovement(
            business_id=actor.business_id,
            product_id=product.id,
            movement_type=str(MovementType.SALE_REVERSAL),
            quantity_change=qty,
            previous_quantity=prev_qty,
            new_quantity=new_qty,
            unit_cost_snapshot=unit_cost_snapshot.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            reference_type="sale_cancellation",
            reference_id=sale_id,
            reason=reason,
            actor_id=actor.id,
            idempotency_key=idempotency_key,
        )
        db.add(mov)
        movements.append(mov)

    await db.flush()
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=[
            (products_by_id[m.product_id], m.previous_quantity, m.new_quantity) for m in movements
        ],
    )
    return movements


async def restock_returned_items(
    db: AsyncSession,
    actor: User,
    *,
    return_id: uuid.UUID,
    reason: str,
    items: list[tuple[uuid.UUID, int, Decimal]],
    idempotency_key: str | None = None,
) -> list[InventoryMovement]:
    """Atomically restock eligible returned items (SALE_RETURN) using original cost snapshots."""
    if not items:
        return []

    sorted_items = sorted(items, key=lambda entry: entry[0])
    product_ids = [entry[0] for entry in sorted_items]

    locked_rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.id.in_(product_ids),
                    Product.business_id == actor.business_id,
                )
                .order_by(Product.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in locked_rows}

    movements: list[InventoryMovement] = []
    for product_id, qty, original_unit_cost in sorted_items:
        product = products_by_id.get(product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        prev_qty = product.current_stock
        new_qty = prev_qty + qty

        if prev_qty == 0:
            product.purchase_price = original_unit_cost.quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            total_val = (Decimal(prev_qty) * product.purchase_price) + (
                Decimal(qty) * original_unit_cost
            )
            product.purchase_price = (total_val / Decimal(new_qty)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        product.current_stock = new_qty

        mov = InventoryMovement(
            business_id=actor.business_id,
            product_id=product.id,
            movement_type=str(MovementType.SALE_RETURN),
            quantity_change=qty,
            previous_quantity=prev_qty,
            new_quantity=new_qty,
            unit_cost_snapshot=original_unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            reference_type="sale_return",
            reference_id=return_id,
            reason=reason,
            actor_id=actor.id,
            idempotency_key=idempotency_key,
        )
        db.add(mov)
        movements.append(mov)

    await db.flush()
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=[
            (products_by_id[m.product_id], m.previous_quantity, m.new_quantity) for m in movements
        ],
    )
    return movements


async def list_inventory_overview(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    stock_filter: str | None = None,
) -> PaginatedResponse[InventoryOverviewItem]:
    filters = [
        Product.business_id == business_id,
        Product.status == str(EntityStatus.ACTIVE),
    ]
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern)))
    if category_id is not None:
        filters.append(Product.category_id == category_id)
    if stock_filter == "low_stock":
        filters.append(
            and_(
                Product.current_stock > 0,
                Product.current_stock <= Product.min_stock_threshold,
            )
        )
    elif stock_filter == "out_of_stock":
        filters.append(Product.current_stock == 0)

    total = int((await db.execute(select(func.count(Product.id)).where(*filters))).scalar_one())
    stmt = (
        select(Product)
        .options(selectinload(Product.category))
        .where(*filters)
        .order_by(Product.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    items = [
        InventoryOverviewItem(
            product_id=p.id,
            name=p.name,
            sku=p.sku,
            category_id=p.category_id,
            category_name=p.category.name if p.category else None,
            current_stock=p.current_stock,
            min_stock_threshold=p.min_stock_threshold,
            purchase_price=p.purchase_price,
            selling_price=p.selling_price,
            stock_status=compute_stock_status(p.current_stock, p.min_stock_threshold),
            unit=p.unit,
        )
        for p in rows
    ]
    return PaginatedResponse[InventoryOverviewItem](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_inventory_summary(
    db: AsyncSession, business_id: uuid.UUID
) -> InventorySummaryResponse:
    stmt = select(
        func.count(Product.id),
        func.coalesce(func.sum(Product.current_stock), 0),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            Product.current_stock > 0,
                            Product.current_stock <= Product.min_stock_threshold,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(func.sum(case((Product.current_stock == 0, 1), else_=0)), 0),
        func.coalesce(func.sum(Product.current_stock * Product.purchase_price), Decimal("0.00")),
        func.coalesce(func.sum(Product.current_stock * Product.selling_price), Decimal("0.00")),
    ).where(
        Product.business_id == business_id,
        Product.status == str(EntityStatus.ACTIVE),
    )
    row = (await db.execute(stmt)).one()
    return InventorySummaryResponse(
        total_active_products=int(row[0]),
        total_units_in_stock=int(row[1]),
        low_stock_count=int(row[2]),
        out_of_stock_count=int(row[3]),
        inventory_valuation_cost=Decimal(row[4]).quantize(Decimal("0.01")),
        estimated_retail_value=Decimal(row[5]).quantize(Decimal("0.01")),
    )


async def list_movements(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    product_id: uuid.UUID | None = None,
    movement_type: MovementType | None = None,
    actor_id: uuid.UUID | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> PaginatedResponse[InventoryMovementResponse]:
    filters = [InventoryMovement.business_id == business_id]
    if product_id is not None:
        filters.append(InventoryMovement.product_id == product_id)
    if movement_type is not None:
        filters.append(InventoryMovement.movement_type == str(movement_type))
    if actor_id is not None:
        filters.append(InventoryMovement.actor_id == actor_id)
    if start_date is not None:
        filters.append(InventoryMovement.created_at >= start_date)
    if end_date is not None:
        filters.append(InventoryMovement.created_at <= end_date)

    total = int(
        (await db.execute(select(func.count(InventoryMovement.id)).where(*filters))).scalar_one()
    )
    stmt = (
        select(InventoryMovement)
        .options(selectinload(InventoryMovement.product))
        .where(*filters)
        .order_by(InventoryMovement.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return PaginatedResponse[InventoryMovementResponse](
        items=[_to_movement_response(m) for m in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_movement(
    db: AsyncSession, business_id: uuid.UUID, movement_id: uuid.UUID
) -> InventoryMovementResponse:
    stmt = (
        select(InventoryMovement)
        .options(selectinload(InventoryMovement.product))
        .where(
            InventoryMovement.id == movement_id,
            InventoryMovement.business_id == business_id,
        )
    )
    movement = (await db.execute(stmt)).scalar_one_or_none()
    if movement is None:
        raise NotFoundError(message="Inventory movement not found.", code="MOVEMENT_NOT_FOUND")
    return _to_movement_response(movement)


async def reconcile_product_stock(
    db: AsyncSession, business_id: uuid.UUID, product_id: uuid.UUID
) -> tuple[int, int]:
    """Return (product.current_stock, SUM(movement.quantity_change)) for consistency checks."""
    product = (
        await db.execute(
            select(Product).where(Product.id == product_id, Product.business_id == business_id)
        )
    ).scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found.", code="PRODUCT_NOT_FOUND")

    ledger_sum = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(InventoryMovement.quantity_change), 0)).where(
                    InventoryMovement.business_id == business_id,
                    InventoryMovement.product_id == product_id,
                )
            )
        ).scalar_one()
    )
    return product.current_stock, ledger_sum


async def deduct_stock_for_supplier_return(
    db: AsyncSession,
    actor: User,
    *,
    supplier_return_id: uuid.UUID,
    reason: str,
    items: list[tuple[uuid.UUID, int, Decimal]],
    idempotency_key: str | None = None,
) -> list[InventoryMovement]:
    """Atomically lock products in ascending ID order, verify stock, and log SUPPLIER_RETURN."""
    if not items:
        return []

    sorted_items = sorted(items, key=lambda entry: entry[0])
    product_ids = [entry[0] for entry in sorted_items]

    locked_rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.id.in_(product_ids),
                    Product.business_id == actor.business_id,
                )
                .order_by(Product.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in locked_rows}

    for product_id, qty, _unit_cost in sorted_items:
        product = products_by_id.get(product_id)
        if product is None:
            raise NotFoundError(
                message=f"Product '{product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        if qty <= 0:
            raise StockWiseError(
                message="Supplier return quantity must be positive.",
                code="INVALID_QUANTITY",
                status_code=400,
            )
        if product.current_stock < qty:
            raise ConflictError(
                message=(
                    f"Insufficient stock for SKU '{product.sku}' to return to supplier. "
                    f"Available: {product.current_stock}, Requested: {qty}."
                ),
                code="INSUFFICIENT_STOCK",
                details={
                    "product_id": str(product.id),
                    "sku": product.sku,
                    "available": product.current_stock,
                    "requested": qty,
                },
            )

    movements: list[InventoryMovement] = []
    transitions: list[tuple[Product, int, int]] = []
    for product_id, qty, unit_cost in sorted_items:
        product = products_by_id[product_id]
        prev_qty = product.current_stock
        new_qty = prev_qty - qty
        product.current_stock = new_qty
        transitions.append((product, prev_qty, new_qty))

        movement = InventoryMovement(
            business_id=actor.business_id,
            product_id=product.id,
            movement_type=str(MovementType.SUPPLIER_RETURN),
            quantity_change=-qty,
            previous_quantity=prev_qty,
            new_quantity=new_qty,
            unit_cost_snapshot=unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            reference_type="supplier_return",
            reference_id=supplier_return_id,
            reason=reason,
            actor_id=actor.id,
            idempotency_key=idempotency_key,
        )
        db.add(movement)
        movements.append(movement)

    await db.flush()
    await notification_service.queue_stock_transitions(
        db,
        business_id=actor.business_id,
        transitions=transitions,
    )
    return movements
