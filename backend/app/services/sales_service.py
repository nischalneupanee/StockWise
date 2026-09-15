import hashlib
import json
import math
import uuid
from datetime import UTC, date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.models.business import Business, BusinessSetting
from app.models.customer import Customer
from app.models.idempotency import IdempotencyRecord
from app.models.product import Product
from app.models.sale import (
    Payment,
    PaymentMethod,
    PaymentStatus,
    Refund,
    RefundStatus,
    ReturnItem,
    ReturnStatus,
    Sale,
    SaleItem,
    SaleReturn,
    SaleStatus,
)
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.sale import (
    InvoiceResponse,
    PaymentCreateRequest,
    PaymentResponse,
    RefundCreateRequest,
    RefundResponse,
    ReturnCreateRequest,
    ReturnItemResponse,
    ReturnResponse,
    SaleCancelRequest,
    SaleCompleteRequest,
    SaleCreateRequest,
    SaleItemCreateRequest,
    SaleItemResponse,
    SaleListItemResponse,
    SaleResponse,
    SalesSummaryResponse,
    SaleUpdateRequest,
)
from app.services import inventory_service
from app.services.audit_service import record_audit_event

_SALE_SORT_COLUMNS = {
    "created_at": Sale.created_at,
    "completed_at": Sale.completed_at,
    "grand_total": Sale.grand_total,
    "invoice_number": Sale.invoice_number,
}


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _hash_dict(payload_dict: dict[str, Any]) -> str:
    canonical = json.dumps(payload_dict, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _require_idempotency_key(idempotency_key: str | None) -> str:
    if not idempotency_key or not idempotency_key.strip():
        raise StockWiseError(
            message="Idempotency-Key header is required for this operation.",
            code="MISSING_IDEMPOTENCY_KEY",
            status_code=400,
        )
    return idempotency_key.strip()


async def _check_idempotency(
    db: AsyncSession,
    business_id: uuid.UUID,
    endpoint_key: str,
    effective_key: str,
    request_hash: str,
) -> dict[str, Any] | None:
    existing = (
        await db.execute(
            select(IdempotencyRecord)
            .where(
                IdempotencyRecord.business_id == business_id,
                IdempotencyRecord.endpoint == endpoint_key,
                IdempotencyRecord.idempotency_key == effective_key,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise ConflictError(
            message="Idempotency key was already used with a different payload.",
            code="IDEMPOTENCY_KEY_CONFLICT",
        )
    return existing.response_body


def _outstanding_balance(sale: Sale) -> Decimal:
    return _money(max(Decimal("0.00"), sale.grand_total - sale.amount_paid))


def _to_sale_response(sale: Sale) -> SaleResponse:
    return SaleResponse(
        id=sale.id,
        business_id=sale.business_id,
        customer_id=sale.customer_id,
        customer_name=sale.customer.name if sale.customer else "Walk-in Customer",
        invoice_number=sale.invoice_number,
        status=SaleStatus(sale.status),
        payment_status=PaymentStatus(sale.payment_status),
        subtotal=sale.subtotal,
        discount_amount=sale.discount_amount,
        tax_rate=sale.tax_rate,
        tax_amount=sale.tax_amount,
        grand_total=sale.grand_total,
        amount_paid=sale.amount_paid,
        amount_refunded=sale.amount_refunded,
        outstanding_balance=_outstanding_balance(sale),
        notes=sale.notes,
        created_by=sale.created_by,
        completed_by=sale.completed_by,
        cancelled_by=sale.cancelled_by,
        completed_at=sale.completed_at,
        cancelled_at=sale.cancelled_at,
        cancellation_reason=sale.cancellation_reason,
        created_at=sale.created_at,
        updated_at=sale.updated_at,
        items=[SaleItemResponse.model_validate(i) for i in sale.items],
    )


def _to_return_response(ret: SaleReturn) -> ReturnResponse:
    return ReturnResponse(
        id=ret.id,
        business_id=ret.business_id,
        sale_id=ret.sale_id,
        customer_id=ret.customer_id,
        return_number=ret.return_number,
        status=ReturnStatus(ret.status),
        reason=ret.reason,
        refund_amount=ret.refund_amount,
        processed_by=ret.processed_by,
        processed_at=ret.processed_at,
        created_at=ret.created_at,
        items=[
            ReturnItemResponse(
                id=ri.id,
                sale_item_id=ri.sale_item_id,
                product_id=ri.product_id,
                product_name_snapshot=ri.product_name_snapshot,
                sku_snapshot=ri.sku_snapshot,
                quantity_returned=ri.quantity_returned,
                unit_price_snapshot=ri.unit_price_snapshot,
                unit_cost_snapshot=ri.unit_cost_snapshot,
                refund_amount=ri.refund_amount,
                restock_eligible=ri.restock_eligible,
                reason=ri.reason,
            )
            for ri in ret.items
        ],
    )


async def _validate_customer(
    db: AsyncSession, business_id: uuid.UUID, customer_id: uuid.UUID | None
) -> Customer | None:
    if customer_id is None:
        return None
    customer = (
        await db.execute(
            select(Customer).where(Customer.id == customer_id, Customer.business_id == business_id)
        )
    ).scalar_one_or_none()
    if customer is None:
        raise NotFoundError(message="Customer not found.", code="CUSTOMER_NOT_FOUND")
    if customer.status != "active":
        raise StockWiseError(
            message="Selected customer is inactive.",
            code="CUSTOMER_INACTIVE",
            status_code=400,
        )
    return customer


async def _build_sale_items(
    db: AsyncSession,
    business_id: uuid.UUID,
    item_requests: list[SaleItemCreateRequest],
) -> tuple[list[SaleItem], Decimal]:
    seen_products: set[uuid.UUID] = set()
    product_ids: list[uuid.UUID] = []
    for req in item_requests:
        if req.product_id in seen_products:
            raise StockWiseError(
                message="Duplicate product lines are not permitted in a sale.",
                code="DUPLICATE_PRODUCT_IN_SALE",
                status_code=400,
            )
        seen_products.add(req.product_id)
        product_ids.append(req.product_id)

    products = (
        (
            await db.execute(
                select(Product).where(
                    Product.id.in_(product_ids), Product.business_id == business_id
                )
            )
        )
        .scalars()
        .all()
    )
    products_by_id = {p.id: p for p in products}

    built_items: list[SaleItem] = []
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
                message=f"Product '{product.sku}' is archived and cannot be sold.",
                code="PRODUCT_ARCHIVED",
                status_code=400,
            )

        unit_price = _money(req.unit_price if req.unit_price is not None else product.selling_price)
        line_subtotal = _money(Decimal(req.quantity) * unit_price)
        line_discount = _money(req.discount_amount)
        if line_discount > line_subtotal:
            raise StockWiseError(
                message=f"Line discount cannot exceed line subtotal for SKU '{product.sku}'.",
                code="INVALID_DISCOUNT",
                status_code=400,
            )
        line_total = _money(line_subtotal - line_discount)
        subtotal += line_total

        built_items.append(
            SaleItem(
                business_id=business_id,
                product_id=product.id,
                product_name_snapshot=product.name,
                sku_snapshot=product.sku,
                quantity=req.quantity,
                unit_price=unit_price,
                unit_cost=_money(product.purchase_price),
                discount_amount=line_discount,
                line_subtotal=line_subtotal,
                line_total=line_total,
            )
        )

    return built_items, _money(subtotal)


def _compute_sale_totals(
    subtotal: Decimal, discount_amount: Decimal, tax_rate: Decimal
) -> tuple[Decimal, Decimal]:
    if discount_amount > subtotal:
        raise StockWiseError(
            message="Order discount cannot exceed sale subtotal.",
            code="INVALID_DISCOUNT",
            status_code=400,
        )
    taxable = _money(subtotal - discount_amount)
    tax_amount = _money(taxable * tax_rate / Decimal("100"))
    grand_total = _money(taxable + tax_amount)
    return tax_amount, grand_total


async def create_draft_sale(
    db: AsyncSession,
    actor: User,
    payload: SaleCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SaleResponse:
    customer = await _validate_customer(db, actor.business_id, payload.customer_id)
    settings_row = (
        await db.execute(
            select(BusinessSetting).where(BusinessSetting.business_id == actor.business_id)
        )
    ).scalar_one()

    items, subtotal = await _build_sale_items(db, actor.business_id, payload.items)
    tax_rate = payload.tax_rate if payload.tax_rate is not None else settings_row.default_tax_rate
    discount = _money(payload.discount_amount)
    tax_amount, grand_total = _compute_sale_totals(subtotal, discount, tax_rate)

    sale = Sale(
        business_id=actor.business_id,
        customer_id=customer.id if customer else None,
        status=str(SaleStatus.DRAFT),
        payment_status=str(PaymentStatus.UNPAID),
        subtotal=subtotal,
        discount_amount=discount,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        grand_total=grand_total,
        notes=payload.notes,
        created_by=actor.id,
        items=items,
    )
    db.add(sale)
    await db.flush()

    await record_audit_event(
        db,
        event_type="SALE_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="sale",
        entity_id=sale.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"grand_total": str(grand_total)},
    )
    await db.commit()
    return await get_sale(db, actor.business_id, sale.id)


async def get_sale(db: AsyncSession, business_id: uuid.UUID, sale_id: uuid.UUID) -> SaleResponse:
    stmt = (
        select(Sale)
        .options(selectinload(Sale.customer), selectinload(Sale.items))
        .where(Sale.id == sale_id, Sale.business_id == business_id)
    )
    sale = (await db.execute(stmt)).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    return _to_sale_response(sale)


async def list_sales(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    status_filter: SaleStatus | None = None,
    payment_status_filter: PaymentStatus | None = None,
    customer_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> PaginatedResponse[SaleListItemResponse]:
    filters = [Sale.business_id == business_id]
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(or_(Sale.invoice_number.ilike(pattern), Customer.name.ilike(pattern)))
    if status_filter is not None:
        filters.append(Sale.status == str(status_filter))
    if payment_status_filter is not None:
        filters.append(Sale.payment_status == str(payment_status_filter))
    if customer_id is not None:
        filters.append(Sale.customer_id == customer_id)

    if date_from is not None or date_to is not None:
        settings_row = (
            await db.execute(
                select(BusinessSetting).where(BusinessSetting.business_id == business_id)
            )
        ).scalar_one()
        tz = ZoneInfo(settings_row.timezone)
        if date_from is not None:
            start_utc = datetime.combine(date_from, time.min, tzinfo=tz).astimezone(UTC)
            filters.append(Sale.created_at >= start_utc)
        if date_to is not None:
            end_utc = datetime.combine(date_to, time.max, tzinfo=tz).astimezone(UTC)
            filters.append(Sale.created_at <= end_utc)

    total = int(
        (
            await db.execute(
                select(func.count(Sale.id))
                .outerjoin(Customer, Sale.customer_id == Customer.id)
                .where(*filters)
            )
        ).scalar_one()
    )
    sort_col = _SALE_SORT_COLUMNS.get(sort_by, Sale.created_at)
    order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()

    stmt = (
        select(Sale)
        .outerjoin(Customer, Sale.customer_id == Customer.id)
        .options(selectinload(Sale.customer))
        .where(*filters)
        .order_by(order_expr)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    items = [
        SaleListItemResponse(
            id=s.id,
            business_id=s.business_id,
            customer_id=s.customer_id,
            customer_name=s.customer.name if s.customer else "Walk-in Customer",
            invoice_number=s.invoice_number,
            status=SaleStatus(s.status),
            payment_status=PaymentStatus(s.payment_status),
            grand_total=s.grand_total,
            amount_paid=s.amount_paid,
            completed_at=s.completed_at,
            created_at=s.created_at,
        )
        for s in rows
    ]
    return PaginatedResponse[SaleListItemResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def update_draft_sale(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: SaleUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SaleResponse:
    stmt = (
        select(Sale)
        .options(selectinload(Sale.items))
        .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
        .with_for_update()
    )
    sale = (await db.execute(stmt)).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    if sale.status != str(SaleStatus.DRAFT):
        raise ConflictError(
            message="Only DRAFT sales can be edited.",
            code="SALE_INVALID_STATUS",
        )

    if payload.customer_id is not None:
        await _validate_customer(db, actor.business_id, payload.customer_id)
        sale.customer_id = payload.customer_id
    if payload.notes is not None:
        sale.notes = payload.notes

    if payload.items is not None:
        new_items, new_subtotal = await _build_sale_items(db, actor.business_id, payload.items)
        sale.items.clear()
        await db.flush()
        sale.items.extend(new_items)
        sale.subtotal = new_subtotal

    discount = (
        _money(payload.discount_amount)
        if payload.discount_amount is not None
        else sale.discount_amount
    )
    tax_rate = payload.tax_rate if payload.tax_rate is not None else sale.tax_rate
    tax_amount, grand_total = _compute_sale_totals(sale.subtotal, discount, tax_rate)
    sale.discount_amount = discount
    sale.tax_rate = tax_rate
    sale.tax_amount = tax_amount
    sale.grand_total = grand_total

    await record_audit_event(
        db,
        event_type="SALE_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="sale",
        entity_id=sale.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"grand_total": str(grand_total)},
    )
    await db.commit()
    return await get_sale(db, actor.business_id, sale.id)


async def complete_sale(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: SaleCompleteRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SaleResponse:
    effective_key = _require_idempotency_key(idempotency_key)
    endpoint_key = f"POST /sales/{sale_id}/complete"
    request_hash = _hash_dict(payload.model_dump())

    sale = (
        await db.execute(
            select(Sale)
            .options(selectinload(Sale.items), selectinload(Sale.customer))
            .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")

    cached = await _check_idempotency(
        db, actor.business_id, endpoint_key, effective_key, request_hash
    )
    if cached is not None:
        return SaleResponse.model_validate(cached)

    if sale.status != str(SaleStatus.DRAFT):
        raise ConflictError(
            message=f"Cannot complete sale in status '{sale.status}'.",
            code="SALE_INVALID_STATUS",
        )
    if not sale.items:
        raise StockWiseError(
            message="Cannot complete a sale with no line items.",
            code="EMPTY_SALE",
            status_code=400,
        )
    if sale.customer_id is not None:
        await _validate_customer(db, actor.business_id, sale.customer_id)

    settings_row = (
        await db.execute(
            select(BusinessSetting)
            .where(BusinessSetting.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one()

    now_utc = datetime.now(UTC)
    biz_year = now_utc.astimezone(ZoneInfo(settings_row.timezone)).year
    seq = settings_row.next_invoice_seq
    settings_row.next_invoice_seq = seq + 1
    invoice_number = f"{settings_row.invoice_prefix}-{biz_year}-{seq:06d}"

    deduct_items = [(item.product_id, item.quantity) for item in sale.items]
    cost_snapshots = await inventory_service.deduct_stock_for_sale(
        db,
        actor,
        sale_id=sale.id,
        reason=f"Sale {invoice_number}",
        items=deduct_items,
        idempotency_key=effective_key,
    )
    for item in sale.items:
        item.unit_cost = cost_snapshots[item.product_id]

    sale.invoice_number = invoice_number
    sale.status = str(SaleStatus.COMPLETED)
    sale.completed_by = actor.id
    sale.completed_at = now_utc

    if payload.initial_payment is not None:
        pay = payload.initial_payment
        pay_amount = _money(pay.amount)
        if pay_amount > sale.grand_total:
            raise ConflictError(
                message="Initial payment cannot exceed sale grand total.",
                code="OVERPAYMENT_NOT_ALLOWED",
            )
        db.add(
            Payment(
                business_id=actor.business_id,
                sale_id=sale.id,
                recorded_by=actor.id,
                amount=pay_amount,
                payment_method=str(pay.payment_method),
                reference_number=pay.reference_number,
                notes=pay.notes,
            )
        )
        sale.amount_paid = pay_amount
        sale.payment_status = (
            str(PaymentStatus.PAID)
            if pay_amount >= sale.grand_total
            else str(PaymentStatus.PARTIALLY_PAID)
        )
        await record_audit_event(
            db,
            event_type="PAYMENT_RECORDED",
            business_id=actor.business_id,
            actor_id=actor.id,
            entity_type="sale",
            entity_id=sale.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"amount": str(pay_amount), "method": str(pay.payment_method)},
        )

    await record_audit_event(
        db,
        event_type="SALE_COMPLETED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="sale",
        entity_id=sale.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"invoice_number": invoice_number, "grand_total": str(sale.grand_total)},
    )

    await db.flush()
    await db.refresh(sale, attribute_names=["updated_at"])
    response_obj = _to_sale_response(sale)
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
    await db.commit()
    return response_obj


async def record_payment(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: PaymentCreateRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PaymentResponse:
    effective_key = _require_idempotency_key(idempotency_key)
    endpoint_key = f"POST /sales/{sale_id}/payments"
    request_hash = _hash_dict(payload.model_dump())

    sale = (
        await db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")

    cached = await _check_idempotency(
        db, actor.business_id, endpoint_key, effective_key, request_hash
    )
    if cached is not None:
        return PaymentResponse.model_validate(cached)

    if sale.status == str(SaleStatus.CANCELLED):
        raise ConflictError(
            message="Cannot record payment against a cancelled sale.",
            code="SALE_CANCELLED",
        )
    if sale.status == str(SaleStatus.DRAFT):
        raise ConflictError(
            message="Complete the draft sale before recording payments.",
            code="SALE_INVALID_STATUS",
        )

    pay_amount = _money(payload.amount)
    outstanding = _outstanding_balance(sale)
    if pay_amount > outstanding:
        raise ConflictError(
            message=f"Payment ({pay_amount}) exceeds outstanding balance ({outstanding}).",
            code="OVERPAYMENT_NOT_ALLOWED",
            details={"outstanding": str(outstanding), "requested": str(pay_amount)},
        )

    payment = Payment(
        business_id=actor.business_id,
        sale_id=sale.id,
        recorded_by=actor.id,
        amount=pay_amount,
        payment_method=str(payload.payment_method),
        reference_number=payload.reference_number,
        notes=payload.notes,
    )
    db.add(payment)
    await db.flush()

    sale.amount_paid = _money(sale.amount_paid + pay_amount)
    if sale.amount_refunded == Decimal("0.00"):
        sale.payment_status = (
            str(PaymentStatus.PAID)
            if sale.amount_paid >= sale.grand_total
            else str(PaymentStatus.PARTIALLY_PAID)
        )

    await record_audit_event(
        db,
        event_type="PAYMENT_RECORDED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="payment",
        entity_id=payment.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "sale_id": str(sale.id),
            "amount": str(pay_amount),
            "method": str(payload.payment_method),
        },
    )

    response_obj = PaymentResponse.model_validate(payment)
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


async def list_payments(
    db: AsyncSession, business_id: uuid.UUID, sale_id: uuid.UUID
) -> list[PaymentResponse]:
    sale = (
        await db.execute(select(Sale.id).where(Sale.id == sale_id, Sale.business_id == business_id))
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    rows = (
        (
            await db.execute(
                select(Payment)
                .where(Payment.sale_id == sale_id, Payment.business_id == business_id)
                .order_by(Payment.paid_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return [PaymentResponse.model_validate(p) for p in rows]


async def cancel_sale(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: SaleCancelRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SaleResponse:
    effective_key = _require_idempotency_key(idempotency_key)
    endpoint_key = f"POST /sales/{sale_id}/cancel"
    request_hash = _hash_dict(payload.model_dump())

    sale = (
        await db.execute(
            select(Sale)
            .options(selectinload(Sale.items), selectinload(Sale.customer))
            .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")

    cached = await _check_idempotency(
        db, actor.business_id, endpoint_key, effective_key, request_hash
    )
    if cached is not None:
        return SaleResponse.model_validate(cached)

    if sale.status == str(SaleStatus.CANCELLED):
        raise ConflictError(message="Sale is already cancelled.", code="SALE_CANCELLED")
    if sale.status in {str(SaleStatus.PARTIALLY_RETURNED), str(SaleStatus.RETURNED)}:
        raise ConflictError(
            message="Cannot cancel a sale that already has accepted returns.",
            code="SALE_HAS_RETURNS",
        )
    if sale.status != str(SaleStatus.COMPLETED):
        raise ConflictError(
            message=f"Only COMPLETED sales can be cancelled (current: '{sale.status}').",
            code="SALE_INVALID_STATUS",
        )

    reversal_items = [(item.product_id, item.quantity, item.unit_cost) for item in sale.items]
    await inventory_service.restore_stock_for_sale_reversal(
        db,
        actor,
        sale_id=sale.id,
        reason=f"Cancellation of {sale.invoice_number}: {payload.reason.strip()}",
        items=reversal_items,
        idempotency_key=effective_key,
    )

    sale.status = str(SaleStatus.CANCELLED)
    sale.cancelled_by = actor.id
    sale.cancelled_at = datetime.now(UTC)
    sale.cancellation_reason = payload.reason.strip()

    refundable = _money(sale.amount_paid - sale.amount_refunded)
    if payload.refund_collected_payments and refundable > Decimal("0.00"):
        method = payload.refund_method or PaymentMethod.CASH
        refund_row = Refund(
            business_id=actor.business_id,
            sale_id=sale.id,
            amount=refundable,
            refund_method=str(method),
            status=str(RefundStatus.COMPLETED),
            reference_number=payload.refund_reference,
            notes=f"Full refund on sale cancellation: {sale.cancellation_reason}",
            recorded_by=actor.id,
        )
        db.add(refund_row)
        await db.flush()
        sale.amount_refunded = _money(sale.amount_refunded + refundable)
        sale.payment_status = str(PaymentStatus.REFUNDED)
        await record_audit_event(
            db,
            event_type="REFUND_RECORDED",
            business_id=actor.business_id,
            actor_id=actor.id,
            entity_type="refund",
            entity_id=refund_row.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"sale_id": str(sale.id), "amount": str(refundable)},
        )

    await record_audit_event(
        db,
        event_type="SALE_CANCELLED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="sale",
        entity_id=sale.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "invoice_number": sale.invoice_number,
            "reason": sale.cancellation_reason,
        },
    )

    await db.flush()
    await db.refresh(sale, attribute_names=["updated_at"])
    response_obj = _to_sale_response(sale)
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
    await db.commit()
    return response_obj


async def create_return(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: ReturnCreateRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ReturnResponse:
    effective_key = _require_idempotency_key(idempotency_key)
    endpoint_key = f"POST /sales/{sale_id}/returns"
    request_hash = _hash_dict(payload.model_dump())

    sale = (
        await db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")

    cached = await _check_idempotency(
        db, actor.business_id, endpoint_key, effective_key, request_hash
    )
    if cached is not None:
        return ReturnResponse.model_validate(cached)

    if sale.status not in {
        str(SaleStatus.COMPLETED),
        str(SaleStatus.PARTIALLY_RETURNED),
    }:
        raise ConflictError(
            message=f"Cannot process return for sale in status '{sale.status}'.",
            code="SALE_INVALID_STATUS",
        )

    sale_items = (
        (
            await db.execute(
                select(SaleItem)
                .where(SaleItem.sale_id == sale.id)
                .order_by(SaleItem.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    items_by_id = {si.id: si for si in sale_items}

    prior_returned_rows = (
        await db.execute(
            select(
                ReturnItem.sale_item_id, func.coalesce(func.sum(ReturnItem.quantity_returned), 0)
            )
            .join(SaleReturn, ReturnItem.return_id == SaleReturn.id)
            .where(SaleReturn.sale_id == sale.id)
            .group_by(ReturnItem.sale_item_id)
        )
    ).all()
    already_returned: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in prior_returned_rows}

    seen_sale_items: set[uuid.UUID] = set()
    return_items_built: list[ReturnItem] = []
    restock_payload: list[tuple[uuid.UUID, int, Decimal]] = []
    total_return_refund = Decimal("0.00")

    for req_item in payload.items:
        if req_item.sale_item_id in seen_sale_items:
            raise StockWiseError(
                message="Duplicate sale_item_id in return request.",
                code="DUPLICATE_RETURN_ITEM",
                status_code=400,
            )
        seen_sale_items.add(req_item.sale_item_id)

        si = items_by_id.get(req_item.sale_item_id)
        if si is None:
            raise StockWiseError(
                message=f"Sale item '{req_item.sale_item_id}' does not belong to this sale.",
                code="INVALID_SALE_ITEM",
                status_code=400,
            )

        remaining_qty = si.quantity - already_returned.get(si.id, 0)
        if req_item.quantity_returned > remaining_qty:
            raise ConflictError(
                message=(
                    f"Returned quantity ({req_item.quantity_returned}) exceeds "
                    f"remaining returnable quantity ({remaining_qty}) for SKU '{si.sku_snapshot}'."
                ),
                code="RETURN_QUANTITY_EXCEEDED",
            )

        # Pro-rata refundable value accounting for line/order discounts and taxes
        if sale.subtotal > Decimal("0.00"):
            item_share_of_grand = (sale.grand_total * si.line_total) / sale.subtotal
            line_refund = _money(
                item_share_of_grand * Decimal(req_item.quantity_returned) / Decimal(si.quantity)
            )
        else:
            line_refund = Decimal("0.00")

        total_return_refund = _money(total_return_refund + line_refund)
        already_returned[si.id] = already_returned.get(si.id, 0) + req_item.quantity_returned

        return_items_built.append(
            ReturnItem(
                sale_item_id=si.id,
                product_id=si.product_id,
                product_name_snapshot=si.product_name_snapshot,
                sku_snapshot=si.sku_snapshot,
                quantity_returned=req_item.quantity_returned,
                unit_price_snapshot=si.unit_price,
                unit_cost_snapshot=si.unit_cost,
                refund_amount=line_refund,
                restock_eligible=req_item.restock_eligible,
                reason=req_item.reason,
            )
        )
        if req_item.restock_eligible:
            restock_payload.append((si.product_id, req_item.quantity_returned, si.unit_cost))

    settings_row = (
        await db.execute(
            select(BusinessSetting)
            .where(BusinessSetting.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one()
    now_utc = datetime.now(UTC)
    biz_year = now_utc.astimezone(ZoneInfo(settings_row.timezone)).year
    ret_seq = settings_row.next_return_seq
    settings_row.next_return_seq = ret_seq + 1
    return_number = f"RET-{biz_year}-{ret_seq:06d}"

    sale_return = SaleReturn(
        business_id=actor.business_id,
        sale_id=sale.id,
        customer_id=sale.customer_id,
        return_number=return_number,
        status=str(ReturnStatus.ACCEPTED),
        reason=payload.reason.strip(),
        refund_amount=total_return_refund,
        processed_by=actor.id,
        processed_at=now_utc,
        items=return_items_built,
    )
    db.add(sale_return)
    await db.flush()

    if restock_payload:
        await inventory_service.restock_returned_items(
            db,
            actor,
            return_id=sale_return.id,
            reason=f"Customer return {return_number} for {sale.invoice_number}",
            items=restock_payload,
            idempotency_key=effective_key,
        )

    all_returned = all(already_returned.get(si.id, 0) == si.quantity for si in sale_items)
    sale.status = str(SaleStatus.RETURNED) if all_returned else str(SaleStatus.PARTIALLY_RETURNED)

    if payload.issue_refund and total_return_refund > Decimal("0.00"):
        available_to_refund = _money(sale.amount_paid - sale.amount_refunded)
        if total_return_refund > available_to_refund:
            raise ConflictError(
                message=(
                    f"Refund ({total_return_refund}) exceeds collected refundable amount "
                    f"({available_to_refund})."
                ),
                code="REFUND_EXCEEDS_COLLECTED",
            )
        method = payload.refund_method or PaymentMethod.CASH
        refund_row = Refund(
            business_id=actor.business_id,
            sale_id=sale.id,
            return_id=sale_return.id,
            amount=total_return_refund,
            refund_method=str(method),
            status=str(RefundStatus.COMPLETED),
            reference_number=payload.refund_reference,
            notes=f"Refund for return {return_number}",
            recorded_by=actor.id,
        )
        db.add(refund_row)
        await db.flush()
        sale.amount_refunded = _money(sale.amount_refunded + total_return_refund)
        sale.payment_status = (
            str(PaymentStatus.REFUNDED)
            if sale.amount_refunded >= sale.amount_paid
            else str(PaymentStatus.PARTIALLY_REFUNDED)
        )
        await record_audit_event(
            db,
            event_type="REFUND_RECORDED",
            business_id=actor.business_id,
            actor_id=actor.id,
            entity_type="refund",
            entity_id=refund_row.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"sale_id": str(sale.id), "amount": str(total_return_refund)},
        )

    await record_audit_event(
        db,
        event_type="RETURN_ACCEPTED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="return",
        entity_id=sale_return.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "sale_id": str(sale.id),
            "return_number": return_number,
            "refund_amount": str(total_return_refund),
        },
    )

    response_obj = _to_return_response(sale_return)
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


async def list_sale_returns(
    db: AsyncSession, business_id: uuid.UUID, sale_id: uuid.UUID
) -> list[ReturnResponse]:
    sale = (
        await db.execute(select(Sale.id).where(Sale.id == sale_id, Sale.business_id == business_id))
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    rows = (
        (
            await db.execute(
                select(SaleReturn)
                .options(selectinload(SaleReturn.items))
                .where(SaleReturn.sale_id == sale_id, SaleReturn.business_id == business_id)
                .order_by(SaleReturn.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_to_return_response(r) for r in rows]


async def get_return(
    db: AsyncSession, business_id: uuid.UUID, return_id: uuid.UUID
) -> ReturnResponse:
    ret = (
        await db.execute(
            select(SaleReturn)
            .options(selectinload(SaleReturn.items))
            .where(SaleReturn.id == return_id, SaleReturn.business_id == business_id)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return not found.", code="RETURN_NOT_FOUND")
    return _to_return_response(ret)


async def record_refund(
    db: AsyncSession,
    actor: User,
    sale_id: uuid.UUID,
    payload: RefundCreateRequest,
    *,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> RefundResponse:
    effective_key = _require_idempotency_key(idempotency_key)
    endpoint_key = f"POST /sales/{sale_id}/refunds"
    request_hash = _hash_dict(payload.model_dump())

    sale = (
        await db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")

    cached = await _check_idempotency(
        db, actor.business_id, endpoint_key, effective_key, request_hash
    )
    if cached is not None:
        return RefundResponse.model_validate(cached)

    if sale.status == str(SaleStatus.DRAFT):
        raise ConflictError(message="Cannot refund a draft sale.", code="SALE_INVALID_STATUS")

    refund_amount = _money(payload.amount)
    available_collected = _money(sale.amount_paid - sale.amount_refunded)
    if refund_amount > available_collected:
        raise ConflictError(
            message=(
                f"Refund ({refund_amount}) exceeds collected refundable amount "
                f"({available_collected})."
            ),
            code="REFUND_EXCEEDS_COLLECTED",
        )

    # Cap total refunded by eligible amount (full paid for cancelled, or sum of accepted returns)
    if sale.status == str(SaleStatus.CANCELLED):
        eligible_ceiling = sale.amount_paid
    else:
        eligible_ceiling = Decimal(
            (
                await db.execute(
                    select(
                        func.coalesce(func.sum(SaleReturn.refund_amount), Decimal("0.00"))
                    ).where(SaleReturn.sale_id == sale.id)
                )
            ).scalar_one()
        )
    remaining_eligible = _money(eligible_ceiling - sale.amount_refunded)
    if refund_amount > remaining_eligible:
        raise ConflictError(
            message=(
                f"Refund ({refund_amount}) exceeds eligible return/cancellation refund "
                f"({remaining_eligible})."
            ),
            code="REFUND_EXCEEDS_ELIGIBLE",
        )

    refund_row = Refund(
        business_id=actor.business_id,
        sale_id=sale.id,
        return_id=payload.return_id,
        amount=refund_amount,
        refund_method=str(payload.refund_method),
        status=str(RefundStatus.COMPLETED),
        reference_number=payload.reference_number,
        notes=payload.notes,
        recorded_by=actor.id,
    )
    db.add(refund_row)
    await db.flush()

    sale.amount_refunded = _money(sale.amount_refunded + refund_amount)
    sale.payment_status = (
        str(PaymentStatus.REFUNDED)
        if sale.amount_refunded >= sale.amount_paid
        else str(PaymentStatus.PARTIALLY_REFUNDED)
    )

    await record_audit_event(
        db,
        event_type="REFUND_RECORDED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="refund",
        entity_id=refund_row.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"sale_id": str(sale.id), "amount": str(refund_amount)},
    )

    response_obj = RefundResponse.model_validate(refund_row)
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


async def list_refunds(
    db: AsyncSession, business_id: uuid.UUID, sale_id: uuid.UUID
) -> list[RefundResponse]:
    sale = (
        await db.execute(select(Sale.id).where(Sale.id == sale_id, Sale.business_id == business_id))
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    rows = (
        (
            await db.execute(
                select(Refund)
                .where(Refund.sale_id == sale_id, Refund.business_id == business_id)
                .order_by(Refund.refunded_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [RefundResponse.model_validate(r) for r in rows]


async def get_invoice_data(
    db: AsyncSession, business_id: uuid.UUID, sale_id: uuid.UUID
) -> tuple[InvoiceResponse, str]:
    sale = (
        await db.execute(
            select(Sale)
            .options(selectinload(Sale.customer), selectinload(Sale.items))
            .where(Sale.id == sale_id, Sale.business_id == business_id)
        )
    ).scalar_one_or_none()
    if sale is None:
        raise NotFoundError(message="Sale not found.", code="SALE_NOT_FOUND")
    if sale.status == str(SaleStatus.DRAFT) or not sale.invoice_number:
        raise ConflictError(
            message="Invoice is only available after the sale is completed.",
            code="INVOICE_NOT_GENERATED",
        )

    business = (
        await db.execute(
            select(Business)
            .options(selectinload(Business.settings))
            .where(Business.id == business_id)
        )
    ).scalar_one()
    s = business.settings

    invoice = InvoiceResponse(
        invoice_number=sale.invoice_number,
        issued_at=sale.completed_at or sale.created_at,
        currency_code=s.currency_code,
        currency_symbol=s.currency_symbol,
        business_name=business.name,
        business_email=business.email,
        business_phone=business.phone,
        business_address=business.address,
        business_tax_id=business.tax_id,
        customer_name=sale.customer.name if sale.customer else "Walk-in Customer",
        customer_phone=sale.customer.phone if sale.customer else None,
        customer_email=sale.customer.email if sale.customer else None,
        customer_address=sale.customer.address if sale.customer else None,
        status=SaleStatus(sale.status),
        payment_status=PaymentStatus(sale.payment_status),
        subtotal=sale.subtotal,
        discount_amount=sale.discount_amount,
        tax_rate=sale.tax_rate,
        tax_amount=sale.tax_amount,
        grand_total=sale.grand_total,
        amount_paid=sale.amount_paid,
        amount_refunded=sale.amount_refunded,
        outstanding_balance=_outstanding_balance(sale),
        notes=sale.notes,
        footer_note=s.invoice_footer_note,
        items=[SaleItemResponse.model_validate(i) for i in sale.items],
    )
    return invoice, s.timezone


async def get_sales_summary(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> SalesSummaryResponse:
    settings_row = (
        await db.execute(select(BusinessSetting).where(BusinessSetting.business_id == business_id))
    ).scalar_one()
    tz = ZoneInfo(settings_row.timezone)

    filters = [Sale.business_id == business_id]
    if start_date is not None:
        filters.append(
            Sale.created_at >= datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)
        )
    if end_date is not None:
        filters.append(
            Sale.created_at <= datetime.combine(end_date, time.max, tzinfo=tz).astimezone(UTC)
        )

    sales = (await db.execute(select(Sale).where(*filters))).scalars().all()

    completed_statuses = {
        str(SaleStatus.COMPLETED),
        str(SaleStatus.PARTIALLY_RETURNED),
        str(SaleStatus.RETURNED),
    }

    total_count = len(sales)
    completed_count = sum(1 for s in sales if s.status in completed_statuses)
    cancelled_count = sum(1 for s in sales if s.status == str(SaleStatus.CANCELLED))

    gross_sales = Decimal("0.00")
    total_discounts = Decimal("0.00")
    total_taxes = Decimal("0.00")
    net_sales = Decimal("0.00")
    collected = Decimal("0.00")
    receivables = Decimal("0.00")
    refunded = Decimal("0.00")
    by_payment_status: dict[str, int] = {}

    for s in sales:
        by_payment_status[s.payment_status] = by_payment_status.get(s.payment_status, 0) + 1
        if s.status in completed_statuses:
            gross_sales += s.subtotal
            total_discounts += s.discount_amount
            total_taxes += s.tax_amount
            net_sales += s.grand_total
            collected += s.amount_paid
            receivables += max(Decimal("0.00"), s.grand_total - s.amount_paid)
        refunded += s.amount_refunded

    ret_filters = [SaleReturn.business_id == business_id]
    if start_date is not None:
        ret_filters.append(
            SaleReturn.created_at
            >= datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)
        )
    if end_date is not None:
        ret_filters.append(
            SaleReturn.created_at <= datetime.combine(end_date, time.max, tzinfo=tz).astimezone(UTC)
        )
    returned_value = Decimal(
        (
            await db.execute(
                select(func.coalesce(func.sum(SaleReturn.refund_amount), Decimal("0.00"))).where(
                    *ret_filters
                )
            )
        ).scalar_one()
    )

    return SalesSummaryResponse(
        start_date=start_date,
        end_date=end_date,
        total_sales_count=total_count,
        completed_sales_count=completed_count,
        cancelled_sales_count=cancelled_count,
        gross_sales_value=_money(gross_sales),
        total_discounts=_money(total_discounts),
        total_taxes=_money(total_taxes),
        net_sales_value=_money(net_sales),
        amount_collected=_money(collected),
        outstanding_receivables=_money(receivables),
        total_refunded=_money(refunded),
        returned_sales_value=_money(returned_value),
        sales_by_payment_status=by_payment_status,
    )
