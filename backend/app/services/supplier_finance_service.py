import hashlib
import json
import math
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.models.business import Business, BusinessSetting
from app.models.idempotency import IdempotencyRecord
from app.models.product import Product
from app.models.purchase import (
    Purchase,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseStatus,
)
from app.models.supplier import Supplier
from app.models.supplier_finance import (
    PurchaseFinancialStatus,
    SupplierCreditStatus,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierPaymentStatus,
    SupplierReturn,
    SupplierReturnItem,
    SupplierReturnStatus,
)
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.supplier_finance import (
    PurchaseFinancialSummaryResponse,
    PurchaseItemFinancialBreakdown,
    SupplierFinancialSummaryResponse,
    SupplierPaymentAllocationResponse,
    SupplierPaymentCreateRequest,
    SupplierPaymentResponse,
    SupplierPaymentReverseRequest,
    SupplierReturnCancelRequest,
    SupplierReturnCreateRequest,
    SupplierReturnCreditDecisionRequest,
    SupplierReturnItemInput,
    SupplierReturnItemResponse,
    SupplierReturnResponse,
    SupplierReturnUpdateRequest,
    SupplierStatementEntryResponse,
    SupplierStatementResponse,
)
from app.services import inventory_service
from app.services.audit_service import record_audit_event


def _q(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _request_hash(payload: dict) -> str:
    canonical = json.dumps(jsonable_encoder(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _check_idempotency(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    endpoint: str,
    idempotency_key: str,
    req_hash: str,
) -> dict | None:
    existing = (
        await db.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.business_id == business_id,
                IdempotencyRecord.endpoint == endpoint,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if existing.request_hash != req_hash:
        raise ConflictError(
            message="Idempotency-Key was already used with a different request payload.",
            code="IDEMPOTENCY_KEY_REUSE_MISMATCH",
        )
    return existing.response_body


async def _store_idempotency(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    endpoint: str,
    idempotency_key: str,
    req_hash: str,
    status_code: int,
    response_body: dict,
) -> None:
    db.add(
        IdempotencyRecord(
            business_id=business_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=status_code,
            response_body=jsonable_encoder(response_body),
        )
    )


async def _next_sequence_number(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    prefix: str,
    seq_attr: str,
    ref_date: date,
) -> str:
    settings_row = (
        await db.execute(
            select(BusinessSetting)
            .where(BusinessSetting.business_id == business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if settings_row is None:
        raise NotFoundError(message="Business settings not found.", code="SETTINGS_NOT_FOUND")
    seq = int(getattr(settings_row, seq_attr))
    setattr(settings_row, seq_attr, seq + 1)
    return f"{prefix}-{ref_date.year}-{seq:06d}"


async def _get_business_currency(db: AsyncSession, business_id: uuid.UUID) -> str:
    currency = (
        await db.execute(
            select(BusinessSetting.currency_code).where(BusinessSetting.business_id == business_id)
        )
    ).scalar_one_or_none()
    return currency or "NPR"


def _to_payment_response(payment: SupplierPayment) -> SupplierPaymentResponse:
    return SupplierPaymentResponse(
        id=payment.id,
        business_id=payment.business_id,
        supplier_id=payment.supplier_id,
        supplier_name=payment.supplier.name if payment.supplier else None,
        payment_number=payment.payment_number,
        payment_date=payment.payment_date,
        amount=payment.amount,
        currency_code=payment.currency_code,
        payment_method=payment.payment_method,
        reference_number=payment.reference_number,
        notes=payment.notes,
        status=SupplierPaymentStatus(payment.status),
        created_by=payment.created_by,
        reversed_by=payment.reversed_by,
        reversed_at=payment.reversed_at,
        reversal_reason=payment.reversal_reason,
        created_at=payment.created_at,
        updated_at=payment.updated_at,
        allocations=[
            SupplierPaymentAllocationResponse(
                id=a.id,
                purchase_id=a.purchase_id,
                purchase_number=a.purchase.purchase_number if a.purchase else None,
                allocated_amount=a.allocated_amount,
                created_at=a.created_at,
            )
            for a in payment.allocations
        ],
    )


def _to_return_response(ret: SupplierReturn) -> SupplierReturnResponse:
    return SupplierReturnResponse(
        id=ret.id,
        business_id=ret.business_id,
        supplier_id=ret.supplier_id,
        supplier_name=ret.supplier.name if ret.supplier else None,
        purchase_id=ret.purchase_id,
        purchase_number=ret.purchase.purchase_number if ret.purchase else None,
        return_number=ret.return_number,
        status=SupplierReturnStatus(ret.status),
        credit_status=SupplierCreditStatus(ret.credit_status),
        return_date=ret.return_date,
        expected_credit_amount=ret.expected_credit_amount,
        accepted_credit_amount=ret.accepted_credit_amount,
        credit_reason=ret.credit_reason,
        notes=ret.notes,
        created_by=ret.created_by,
        completed_by=ret.completed_by,
        completed_at=ret.completed_at,
        cancelled_by=ret.cancelled_by,
        cancelled_at=ret.cancelled_at,
        cancellation_reason=ret.cancellation_reason,
        credit_confirmed_by=ret.credit_confirmed_by,
        credit_confirmed_at=ret.credit_confirmed_at,
        created_at=ret.created_at,
        updated_at=ret.updated_at,
        items=[SupplierReturnItemResponse.model_validate(i) for i in ret.items],
    )


async def _compute_purchase_financials(
    db: AsyncSession,
    business_id: uuid.UUID,
    purchase: Purchase,
) -> PurchaseFinancialSummaryResponse:
    """Compute purchase financial summary using separate non-multiplying aggregate queries."""
    # 1. Receipt item totals per purchase_item_id
    receipt_rows = (
        await db.execute(
            select(
                PurchaseReceiptItem.purchase_item_id,
                func.coalesce(func.sum(PurchaseReceiptItem.received_quantity), 0),
                func.coalesce(func.sum(PurchaseReceiptItem.line_total), Decimal("0.00")),
            )
            .where(PurchaseReceiptItem.purchase_id == purchase.id)
            .group_by(PurchaseReceiptItem.purchase_item_id)
        )
    ).all()
    received_by_item: dict[uuid.UUID, tuple[int, Decimal]] = {
        row[0]: (int(row[1]), _q(Decimal(row[2]))) for row in receipt_rows
    }

    # 2. Completed returned quantities per purchase_item_id
    returned_rows = (
        await db.execute(
            select(
                SupplierReturnItem.purchase_item_id,
                func.coalesce(func.sum(SupplierReturnItem.quantity), 0),
            )
            .join(
                SupplierReturn,
                SupplierReturn.id == SupplierReturnItem.supplier_return_id,
            )
            .where(
                SupplierReturn.business_id == business_id,
                SupplierReturn.purchase_id == purchase.id,
                SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
            )
            .group_by(SupplierReturnItem.purchase_item_id)
        )
    ).all()
    returned_by_item: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in returned_rows}

    # 3. Accepted & pending credits for this purchase
    accepted_credits = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierReturn.accepted_credit_amount), 0)).where(
                        SupplierReturn.business_id == business_id,
                        SupplierReturn.purchase_id == purchase.id,
                        SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                        SupplierReturn.credit_status.in_(
                            [
                                str(SupplierCreditStatus.CONFIRMED),
                                str(SupplierCreditStatus.PARTIALLY_ACCEPTED),
                            ]
                        ),
                    )
                )
            ).scalar_one()
        )
    )
    pending_credits = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierReturn.expected_credit_amount), 0)).where(
                        SupplierReturn.business_id == business_id,
                        SupplierReturn.purchase_id == purchase.id,
                        SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                        SupplierReturn.credit_status
                        == str(SupplierCreditStatus.PENDING_CONFIRMATION),
                    )
                )
            ).scalar_one()
        )
    )

    # 4. Posted payments allocated to this purchase
    payments_allocated = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierPaymentAllocation.allocated_amount), 0))
                    .join(
                        SupplierPayment,
                        SupplierPayment.id == SupplierPaymentAllocation.payment_id,
                    )
                    .where(
                        SupplierPaymentAllocation.business_id == business_id,
                        SupplierPaymentAllocation.purchase_id == purchase.id,
                        SupplierPayment.status == str(SupplierPaymentStatus.POSTED),
                    )
                )
            ).scalar_one()
        )
    )

    # 5. Available stock per product
    product_ids = [item.product_id for item in purchase.items]
    stock_by_product: dict[uuid.UUID, int] = {}
    if product_ids:
        stock_rows = (
            await db.execute(
                select(Product.id, Product.current_stock).where(Product.id.in_(product_ids))
            )
        ).all()
        stock_by_product = {row[0]: int(row[1]) for row in stock_rows}

    item_breakdowns: list[PurchaseItemFinancialBreakdown] = []
    total_ordered_qty = 0
    total_received_qty = 0
    total_returned_qty = 0
    received_purchase_value = Decimal("0.00")

    for item in purchase.items:
        rec_qty, rec_val = received_by_item.get(
            item.id, (item.received_quantity, _q(item.unit_cost * item.received_quantity))
        )
        ret_qty = returned_by_item.get(item.id, 0)
        net_qty = max(0, rec_qty - ret_qty)
        avail_stock = stock_by_product.get(item.product_id, 0)
        returnable_qty = max(0, min(net_qty, avail_stock))

        total_ordered_qty += item.ordered_quantity
        total_received_qty += rec_qty
        total_returned_qty += ret_qty
        received_purchase_value += rec_val

        item_breakdowns.append(
            PurchaseItemFinancialBreakdown(
                purchase_item_id=item.id,
                product_id=item.product_id,
                product_name_snapshot=item.product_name_snapshot,
                sku_snapshot=item.sku_snapshot,
                ordered_quantity=item.ordered_quantity,
                received_quantity=rec_qty,
                returned_quantity=ret_qty,
                net_received_quantity=net_qty,
                returnable_quantity=returnable_qty,
                available_stock=avail_stock,
                unit_cost=item.unit_cost,
                received_value=rec_val,
            )
        )

    received_purchase_value = _q(received_purchase_value)
    net_liability = _q(received_purchase_value - accepted_credits)
    outstanding_payable = _q(net_liability - payments_allocated)

    if received_purchase_value == Decimal("0.00"):
        fin_status = PurchaseFinancialStatus.UNPAID
    elif outstanding_payable == Decimal("0.00"):
        fin_status = PurchaseFinancialStatus.PAID
    elif payments_allocated > Decimal("0.00") or accepted_credits > Decimal("0.00"):
        fin_status = PurchaseFinancialStatus.PARTIALLY_PAID
    else:
        fin_status = PurchaseFinancialStatus.UNPAID

    return PurchaseFinancialSummaryResponse(
        purchase_id=purchase.id,
        purchase_number=purchase.purchase_number,
        supplier_id=purchase.supplier_id,
        supplier_name=purchase.supplier.name if purchase.supplier else "",
        purchase_status=purchase.status,
        financial_status=fin_status,
        ordered_quantity=total_ordered_qty,
        received_quantity=total_received_qty,
        returned_quantity=total_returned_qty,
        net_received_quantity=max(0, total_received_qty - total_returned_qty),
        received_purchase_value=received_purchase_value,
        accepted_supplier_credits=accepted_credits,
        pending_expected_credits=pending_credits,
        net_purchase_liability=net_liability,
        payments_allocated=payments_allocated,
        outstanding_payable=outstanding_payable,
        items=item_breakdowns,
    )


async def get_purchase_financial_summary(
    db: AsyncSession,
    business_id: uuid.UUID,
    purchase_id: uuid.UUID,
) -> PurchaseFinancialSummaryResponse:
    purchase = (
        await db.execute(
            select(Purchase)
            .options(selectinload(Purchase.supplier), selectinload(Purchase.items))
            .where(Purchase.id == purchase_id, Purchase.business_id == business_id)
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    return await _compute_purchase_financials(db, business_id, purchase)


async def get_supplier_financial_summary(
    db: AsyncSession,
    business_id: uuid.UUID,
    supplier_id: uuid.UUID,
) -> SupplierFinancialSummaryResponse:
    supplier = (
        await db.execute(
            select(Supplier).where(Supplier.id == supplier_id, Supplier.business_id == business_id)
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")

    currency_code = await _get_business_currency(db, business_id)

    gross_received = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(PurchaseReceipt.total_received_value), 0))
                    .join(Purchase, Purchase.id == PurchaseReceipt.purchase_id)
                    .where(
                        Purchase.business_id == business_id,
                        Purchase.supplier_id == supplier_id,
                    )
                )
            ).scalar_one()
        )
    )

    accepted_credits = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierReturn.accepted_credit_amount), 0)).where(
                        SupplierReturn.business_id == business_id,
                        SupplierReturn.supplier_id == supplier_id,
                        SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                        SupplierReturn.credit_status.in_(
                            [
                                str(SupplierCreditStatus.CONFIRMED),
                                str(SupplierCreditStatus.PARTIALLY_ACCEPTED),
                            ]
                        ),
                    )
                )
            ).scalar_one()
        )
    )

    pending_credits = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierReturn.expected_credit_amount), 0)).where(
                        SupplierReturn.business_id == business_id,
                        SupplierReturn.supplier_id == supplier_id,
                        SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                        SupplierReturn.credit_status
                        == str(SupplierCreditStatus.PENDING_CONFIRMATION),
                    )
                )
            ).scalar_one()
        )
    )

    payments_made = _q(
        Decimal(
            (
                await db.execute(
                    select(func.coalesce(func.sum(SupplierPaymentAllocation.allocated_amount), 0))
                    .join(
                        SupplierPayment,
                        SupplierPayment.id == SupplierPaymentAllocation.payment_id,
                    )
                    .where(
                        SupplierPayment.business_id == business_id,
                        SupplierPayment.supplier_id == supplier_id,
                        SupplierPayment.status == str(SupplierPaymentStatus.POSTED),
                    )
                )
            ).scalar_one()
        )
    )

    purchase_agg = (
        await db.execute(
            select(
                func.count(Purchase.id),
                func.max(Purchase.order_date),
            ).where(
                Purchase.business_id == business_id,
                Purchase.supplier_id == supplier_id,
                Purchase.status != str(PurchaseStatus.CANCELLED),
            )
        )
    ).one()
    purchase_count = int(purchase_agg[0] or 0)
    last_purchase_date = purchase_agg[1]

    last_payment_date = (
        await db.execute(
            select(func.max(SupplierPayment.payment_date)).where(
                SupplierPayment.business_id == business_id,
                SupplierPayment.supplier_id == supplier_id,
                SupplierPayment.status == str(SupplierPaymentStatus.POSTED),
            )
        )
    ).scalar_one()

    net_liability = _q(gross_received - accepted_credits)
    outstanding_payable = _q(net_liability - payments_made)

    return SupplierFinancialSummaryResponse(
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        currency_code=currency_code,
        gross_received_purchase_value=gross_received,
        accepted_supplier_credits=accepted_credits,
        pending_expected_credits=pending_credits,
        net_purchase_liability=net_liability,
        payments_made=payments_made,
        outstanding_payable=outstanding_payable,
        purchase_count=purchase_count,
        last_purchase_date=last_purchase_date,
        last_payment_date=last_payment_date,
    )


_ENTRY_TYPE_RANK = {
    "PURCHASE_RECEIPT": 0,
    "SUPPLIER_CREDIT": 1,
    "SUPPLIER_PAYMENT": 2,
    "PAYMENT_REVERSAL": 3,
}


async def get_supplier_statement_data(
    db: AsyncSession,
    business_id: uuid.UUID,
    supplier_id: uuid.UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[
    Business | None,
    Supplier,
    str,
    Decimal,
    Decimal,
    list[SupplierStatementEntryResponse],
]:
    if start_date and end_date and start_date > end_date:
        raise StockWiseError(
            message="start_date cannot be after end_date.",
            code="INVALID_DATE_RANGE",
            status_code=400,
        )

    supplier = (
        await db.execute(
            select(Supplier).where(Supplier.id == supplier_id, Supplier.business_id == business_id)
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")

    business = (
        await db.execute(select(Business).where(Business.id == business_id))
    ).scalar_one_or_none()
    currency_code = await _get_business_currency(db, business_id)

    receipts = (
        await db.execute(
            select(PurchaseReceipt, Purchase.purchase_number)
            .join(Purchase, Purchase.id == PurchaseReceipt.purchase_id)
            .where(
                Purchase.business_id == business_id,
                Purchase.supplier_id == supplier_id,
                PurchaseReceipt.total_received_value > Decimal("0.00"),
            )
        )
    ).all()

    raw_events: list[dict] = []
    for rec, po_num in receipts:
        raw_events.append(
            {
                "entry_date": rec.received_date,
                "created_at": rec.created_at,
                "entry_type": "PURCHASE_RECEIPT",
                "reference_id": rec.purchase_id,
                "reference_number": rec.receipt_number,
                "description": f"Goods received against {po_num}",
                "direction": "INCREASE",
                "amount": _q(rec.total_received_value),
            }
        )

    credits = (
        (
            await db.execute(
                select(SupplierReturn).where(
                    SupplierReturn.business_id == business_id,
                    SupplierReturn.supplier_id == supplier_id,
                    SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
                    SupplierReturn.credit_status.in_(
                        [
                            str(SupplierCreditStatus.CONFIRMED),
                            str(SupplierCreditStatus.PARTIALLY_ACCEPTED),
                        ]
                    ),
                    SupplierReturn.accepted_credit_amount > Decimal("0.00"),
                )
            )
        )
        .scalars()
        .all()
    )
    for ret in credits:
        eff_dt = ret.credit_confirmed_at or ret.completed_at or ret.created_at
        raw_events.append(
            {
                "entry_date": eff_dt.date(),
                "created_at": eff_dt,
                "entry_type": "SUPPLIER_CREDIT",
                "reference_id": ret.id,
                "reference_number": ret.return_number,
                "description": f"Supplier credit ({ret.credit_status})",
                "direction": "DECREASE",
                "amount": _q(ret.accepted_credit_amount),
            }
        )

    payments = (
        (
            await db.execute(
                select(SupplierPayment).where(
                    SupplierPayment.business_id == business_id,
                    SupplierPayment.supplier_id == supplier_id,
                )
            )
        )
        .scalars()
        .all()
    )
    for pay in payments:
        raw_events.append(
            {
                "entry_date": pay.payment_date,
                "created_at": pay.created_at,
                "entry_type": "SUPPLIER_PAYMENT",
                "reference_id": pay.id,
                "reference_number": pay.payment_number,
                "description": f"Payment ({pay.payment_method})",
                "direction": "DECREASE",
                "amount": _q(pay.amount),
            }
        )
        if pay.status == str(SupplierPaymentStatus.REVERSED) and pay.reversed_at is not None:
            raw_events.append(
                {
                    "entry_date": pay.reversed_at.date(),
                    "created_at": pay.reversed_at,
                    "entry_type": "PAYMENT_REVERSAL",
                    "reference_id": pay.id,
                    "reference_number": pay.payment_number,
                    "description": (
                        f"Reversal of {pay.payment_number}: {pay.reversal_reason or ''}".strip()
                    ),
                    "direction": "INCREASE",
                    "amount": _q(pay.amount),
                }
            )

    raw_events.sort(
        key=lambda e: (
            e["entry_date"],
            e["created_at"],
            _ENTRY_TYPE_RANK[e["entry_type"]],
            str(e["reference_id"]),
        )
    )

    opening_balance = Decimal("0.00")
    running = Decimal("0.00")
    filtered_entries: list[SupplierStatementEntryResponse] = []

    for ev in raw_events:
        delta = ev["amount"] if ev["direction"] == "INCREASE" else -ev["amount"]
        if start_date and ev["entry_date"] < start_date:
            opening_balance = _q(opening_balance + delta)
            running = opening_balance
            continue
        if end_date and ev["entry_date"] > end_date:
            continue
        running = _q(running + delta)
        filtered_entries.append(
            SupplierStatementEntryResponse(
                entry_date=ev["entry_date"],
                created_at=ev["created_at"],
                entry_type=ev["entry_type"],
                reference_id=ev["reference_id"],
                reference_number=ev["reference_number"],
                description=ev["description"],
                direction=ev["direction"],
                amount=ev["amount"],
                running_balance=running,
            )
        )

    closing_balance = running if filtered_entries else opening_balance
    return business, supplier, currency_code, opening_balance, closing_balance, filtered_entries


async def get_supplier_statement(
    db: AsyncSession,
    business_id: uuid.UUID,
    supplier_id: uuid.UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> SupplierStatementResponse:
    (
        _business,
        supplier,
        currency_code,
        opening_balance,
        closing_balance,
        filtered_entries,
    ) = await get_supplier_statement_data(
        db,
        business_id,
        supplier_id,
        start_date=start_date,
        end_date=end_date,
    )
    total = len(filtered_entries)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    page_items = filtered_entries[offset : offset + page_size]

    return SupplierStatementResponse(
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        currency_code=currency_code,
        opening_balance=opening_balance,
        closing_balance=closing_balance,
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def create_supplier_payment(
    db: AsyncSession,
    actor: User,
    payload: SupplierPaymentCreateRequest,
    *,
    idempotency_key: str,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierPaymentResponse:
    endpoint = "POST /api/v1/supplier-payments"
    req_hash = _request_hash(payload.model_dump())
    cached = await _check_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
    )
    if cached is not None:
        return SupplierPaymentResponse.model_validate(cached)

    supplier = (
        await db.execute(
            select(Supplier)
            .where(Supplier.id == payload.supplier_id, Supplier.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")

    purchase_ids = sorted([a.purchase_id for a in payload.allocations])
    locked_purchases = (
        (
            await db.execute(
                select(Purchase)
                .options(selectinload(Purchase.supplier), selectinload(Purchase.items))
                .where(
                    Purchase.id.in_(purchase_ids),
                    Purchase.business_id == actor.business_id,
                )
                .order_by(Purchase.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    purchases_by_id = {p.id: p for p in locked_purchases}

    for alloc in payload.allocations:
        purchase = purchases_by_id.get(alloc.purchase_id)
        if purchase is None:
            raise NotFoundError(
                message=f"Purchase '{alloc.purchase_id}' not found.",
                code="PURCHASE_NOT_FOUND",
            )
        if purchase.supplier_id != supplier.id:
            raise ConflictError(
                message=(
                    f"Purchase '{purchase.purchase_number}' does not belong to supplier "
                    f"'{supplier.name}'."
                ),
                code="SUPPLIER_PURCHASE_MISMATCH",
            )
        fin = await _compute_purchase_financials(db, actor.business_id, purchase)
        if fin.received_purchase_value <= Decimal("0.00"):
            raise ConflictError(
                message=(
                    f"Purchase '{purchase.purchase_number}' has no received goods and cannot "
                    "receive payment allocation."
                ),
                code="PURCHASE_NOT_RECEIVED",
            )
        if _q(alloc.allocated_amount) > fin.outstanding_payable:
            raise ConflictError(
                message=(
                    f"Allocation {alloc.allocated_amount} exceeds outstanding payable "
                    f"{fin.outstanding_payable} for purchase '{purchase.purchase_number}'."
                ),
                code="ALLOCATION_EXCEEDS_PAYABLE",
            )

    currency_code = await _get_business_currency(db, actor.business_id)
    payment_number = await _next_sequence_number(
        db,
        business_id=actor.business_id,
        prefix="SP",
        seq_attr="next_supplier_payment_seq",
        ref_date=payload.payment_date,
    )

    payment = SupplierPayment(
        business_id=actor.business_id,
        supplier_id=supplier.id,
        payment_number=payment_number,
        payment_date=payload.payment_date,
        amount=_q(payload.amount),
        currency_code=currency_code,
        payment_method=str(payload.payment_method),
        reference_number=payload.reference_number.strip() if payload.reference_number else None,
        notes=payload.notes.strip() if payload.notes else None,
        status=str(SupplierPaymentStatus.POSTED),
        created_by=actor.id,
    )
    db.add(payment)
    await db.flush()

    for alloc in payload.allocations:
        db.add(
            SupplierPaymentAllocation(
                business_id=actor.business_id,
                payment_id=payment.id,
                purchase_id=alloc.purchase_id,
                allocated_amount=_q(alloc.allocated_amount),
            )
        )

    await db.flush()

    loaded = (
        await db.execute(
            select(SupplierPayment)
            .options(
                selectinload(SupplierPayment.supplier),
                selectinload(SupplierPayment.allocations).selectinload(
                    SupplierPaymentAllocation.purchase
                ),
            )
            .where(SupplierPayment.id == payment.id)
        )
    ).scalar_one()

    await record_audit_event(
        db,
        event_type="SUPPLIER_PAYMENT_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_payment",
        entity_id=payment.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "payment_number": payment.payment_number,
            "supplier_id": str(supplier.id),
            "amount": str(payment.amount),
            "allocations": [
                {"purchase_id": str(a.purchase_id), "amount": str(_q(a.allocated_amount))}
                for a in payload.allocations
            ],
        },
    )

    resp = _to_payment_response(loaded)
    await _store_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
        status_code=201,
        response_body=resp.model_dump(mode="json"),
    )
    await db.commit()
    return resp


async def list_supplier_payments(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    supplier_id: uuid.UUID | None = None,
    purchase_id: uuid.UUID | None = None,
    status_filter: SupplierPaymentStatus | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[SupplierPaymentResponse]:
    filters = [SupplierPayment.business_id == business_id]
    if supplier_id is not None:
        filters.append(SupplierPayment.supplier_id == supplier_id)
    if status_filter is not None:
        filters.append(SupplierPayment.status == str(status_filter))
    if purchase_id is not None:
        filters.append(
            SupplierPayment.id.in_(
                select(SupplierPaymentAllocation.payment_id).where(
                    SupplierPaymentAllocation.purchase_id == purchase_id
                )
            )
        )

    total = int(
        (await db.execute(select(func.count(SupplierPayment.id)).where(*filters))).scalar_one()
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    rows = (
        (
            await db.execute(
                select(SupplierPayment)
                .options(
                    selectinload(SupplierPayment.supplier),
                    selectinload(SupplierPayment.allocations).selectinload(
                        SupplierPaymentAllocation.purchase
                    ),
                )
                .where(*filters)
                .order_by(SupplierPayment.payment_date.desc(), SupplierPayment.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse[SupplierPaymentResponse](
        items=[_to_payment_response(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_supplier_payment(
    db: AsyncSession,
    business_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> SupplierPaymentResponse:
    payment = (
        await db.execute(
            select(SupplierPayment)
            .options(
                selectinload(SupplierPayment.supplier),
                selectinload(SupplierPayment.allocations).selectinload(
                    SupplierPaymentAllocation.purchase
                ),
            )
            .where(SupplierPayment.id == payment_id, SupplierPayment.business_id == business_id)
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFoundError(
            message="Supplier payment not found.", code="SUPPLIER_PAYMENT_NOT_FOUND"
        )
    return _to_payment_response(payment)


async def reverse_supplier_payment(
    db: AsyncSession,
    actor: User,
    payment_id: uuid.UUID,
    payload: SupplierPaymentReverseRequest,
    *,
    idempotency_key: str,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierPaymentResponse:
    endpoint = f"POST /api/v1/supplier-payments/{payment_id}/reverse"
    req_hash = _request_hash(payload.model_dump())
    cached = await _check_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
    )
    if cached is not None:
        return SupplierPaymentResponse.model_validate(cached)

    payment = (
        await db.execute(
            select(SupplierPayment)
            .options(
                selectinload(SupplierPayment.supplier),
                selectinload(SupplierPayment.allocations).selectinload(
                    SupplierPaymentAllocation.purchase
                ),
            )
            .where(
                SupplierPayment.id == payment_id,
                SupplierPayment.business_id == actor.business_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFoundError(
            message="Supplier payment not found.", code="SUPPLIER_PAYMENT_NOT_FOUND"
        )
    if payment.status == str(SupplierPaymentStatus.REVERSED):
        raise ConflictError(
            message="Supplier payment has already been reversed.",
            code="PAYMENT_ALREADY_REVERSED",
        )

    # Lock allocated purchase rows in ascending ID order to serialize concurrent credits/payments
    alloc_purchase_ids = sorted({a.purchase_id for a in payment.allocations})
    if alloc_purchase_ids:
        await db.execute(
            select(Purchase.id)
            .where(Purchase.id.in_(alloc_purchase_ids))
            .order_by(Purchase.id.asc())
            .with_for_update()
        )

    payment.status = str(SupplierPaymentStatus.REVERSED)
    payment.reversed_by = actor.id
    payment.reversed_at = datetime.now(UTC)
    payment.reversal_reason = payload.reason.strip()
    await db.flush()
    await db.refresh(payment, ["updated_at"])

    await record_audit_event(
        db,
        event_type="SUPPLIER_PAYMENT_REVERSED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_payment",
        entity_id=payment.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "payment_number": payment.payment_number,
            "amount": str(payment.amount),
            "reason": payment.reversal_reason,
        },
    )

    resp = _to_payment_response(payment)
    await _store_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
        status_code=200,
        response_body=resp.model_dump(mode="json"),
    )
    await db.commit()
    return resp


async def _get_completed_returned_qty_map(
    db: AsyncSession,
    business_id: uuid.UUID,
    purchase_id: uuid.UUID,
) -> dict[uuid.UUID, int]:
    rows = (
        await db.execute(
            select(
                SupplierReturnItem.purchase_item_id,
                func.coalesce(func.sum(SupplierReturnItem.quantity), 0),
            )
            .join(SupplierReturn, SupplierReturn.id == SupplierReturnItem.supplier_return_id)
            .where(
                SupplierReturn.business_id == business_id,
                SupplierReturn.purchase_id == purchase_id,
                SupplierReturn.status == str(SupplierReturnStatus.COMPLETED),
            )
            .group_by(SupplierReturnItem.purchase_item_id)
        )
    ).all()
    return {row[0]: int(row[1]) for row in rows}


async def _get_weighted_unit_cost_map(
    db: AsyncSession,
    purchase_id: uuid.UUID,
) -> dict[uuid.UUID, Decimal]:
    rows = (
        await db.execute(
            select(
                PurchaseReceiptItem.purchase_item_id,
                func.coalesce(func.sum(PurchaseReceiptItem.received_quantity), 0),
                func.coalesce(func.sum(PurchaseReceiptItem.line_total), Decimal("0.00")),
            )
            .where(PurchaseReceiptItem.purchase_id == purchase_id)
            .group_by(PurchaseReceiptItem.purchase_item_id)
        )
    ).all()
    cost_map: dict[uuid.UUID, Decimal] = {}
    for item_id, qty, total in rows:
        if int(qty) > 0:
            cost_map[item_id] = _q(Decimal(total) / Decimal(int(qty)))
    return cost_map


async def _build_return_items_from_input(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    purchase: Purchase,
    items_input: list[SupplierReturnItemInput],
) -> tuple[list[SupplierReturnItem], Decimal]:
    items_by_id = {i.id: i for i in purchase.items}
    returned_map = await _get_completed_returned_qty_map(db, business_id, purchase.id)
    receipt_cost_map = await _get_weighted_unit_cost_map(db, purchase.id)

    built: list[SupplierReturnItem] = []
    expected_total = Decimal("0.00")

    for inp in items_input:
        po_item = items_by_id.get(inp.purchase_item_id)
        if po_item is None:
            raise NotFoundError(
                message=f"Purchase item '{inp.purchase_item_id}' not found on purchase.",
                code="PURCHASE_ITEM_NOT_FOUND",
            )
        already_returned = returned_map.get(po_item.id, 0)
        returnable = po_item.received_quantity - already_returned
        if inp.quantity > returnable:
            raise ConflictError(
                message=(
                    f"Cannot return {inp.quantity} of '{po_item.sku_snapshot}'. "
                    f"Received: {po_item.received_quantity}, "
                    f"Previously returned: {already_returned}, "
                    f"Returnable: {max(0, returnable)}."
                ),
                code="RETURN_QUANTITY_EXCEEDED",
            )

        unit_cost = receipt_cost_map.get(po_item.id, _q(po_item.unit_cost))
        line_credit = _q(unit_cost * Decimal(inp.quantity))
        expected_total = _q(expected_total + line_credit)

        built.append(
            SupplierReturnItem(
                business_id=business_id,
                purchase_item_id=po_item.id,
                product_id=po_item.product_id,
                product_name_snapshot=po_item.product_name_snapshot,
                sku_snapshot=po_item.sku_snapshot,
                quantity=inp.quantity,
                unit_cost_snapshot=unit_cost,
                line_credit_amount=line_credit,
                reason=inp.reason.strip() if inp.reason else None,
            )
        )

    return built, expected_total


async def create_supplier_return_draft(
    db: AsyncSession,
    actor: User,
    payload: SupplierReturnCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierReturnResponse:
    purchase = (
        await db.execute(
            select(Purchase)
            .options(selectinload(Purchase.supplier), selectinload(Purchase.items))
            .where(Purchase.id == payload.purchase_id, Purchase.business_id == actor.business_id)
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise NotFoundError(message="Purchase order not found.", code="PURCHASE_NOT_FOUND")
    if purchase.status not in {
        str(PurchaseStatus.PARTIALLY_RECEIVED),
        str(PurchaseStatus.RECEIVED),
    }:
        raise ConflictError(
            message="Supplier returns can only be created for received purchases.",
            code="PURCHASE_NOT_RECEIVED",
        )

    built_items, expected_total = await _build_return_items_from_input(
        db,
        business_id=actor.business_id,
        purchase=purchase,
        items_input=payload.items,
    )
    return_number = await _next_sequence_number(
        db,
        business_id=actor.business_id,
        prefix="SR",
        seq_attr="next_supplier_return_seq",
        ref_date=payload.return_date,
    )

    ret = SupplierReturn(
        business_id=actor.business_id,
        supplier_id=purchase.supplier_id,
        purchase_id=purchase.id,
        return_number=return_number,
        status=str(SupplierReturnStatus.DRAFT),
        credit_status=str(SupplierCreditStatus.NOT_APPLICABLE),
        return_date=payload.return_date,
        expected_credit_amount=expected_total,
        accepted_credit_amount=Decimal("0.00"),
        notes=payload.notes.strip() if payload.notes else None,
        created_by=actor.id,
        items=built_items,
    )
    db.add(ret)
    await db.flush()

    await record_audit_event(
        db,
        event_type="SUPPLIER_RETURN_DRAFT_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_return",
        entity_id=ret.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "return_number": ret.return_number,
            "purchase_id": str(purchase.id),
            "expected_credit_amount": str(expected_total),
        },
    )
    await db.commit()
    return await get_supplier_return(db, actor.business_id, ret.id)


async def update_supplier_return_draft(
    db: AsyncSession,
    actor: User,
    return_id: uuid.UUID,
    payload: SupplierReturnUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierReturnResponse:
    ret = (
        await db.execute(
            select(SupplierReturn)
            .options(
                selectinload(SupplierReturn.items),
                selectinload(SupplierReturn.purchase).selectinload(Purchase.items),
            )
            .where(SupplierReturn.id == return_id, SupplierReturn.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Supplier return not found.", code="SUPPLIER_RETURN_NOT_FOUND")
    if ret.status != str(SupplierReturnStatus.DRAFT):
        raise ConflictError(
            message="Only DRAFT supplier returns can be edited.",
            code="SUPPLIER_RETURN_NOT_EDITABLE",
        )

    if payload.return_date is not None:
        ret.return_date = payload.return_date
    if payload.notes is not None:
        ret.notes = payload.notes.strip() or None
    if payload.items is not None:
        built_items, expected_total = await _build_return_items_from_input(
            db,
            business_id=actor.business_id,
            purchase=ret.purchase,
            items_input=payload.items,
        )
        ret.items.clear()
        await db.flush()
        ret.items.extend(built_items)
        ret.expected_credit_amount = expected_total

    await record_audit_event(
        db,
        event_type="SUPPLIER_RETURN_DRAFT_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_return",
        entity_id=ret.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"return_number": ret.return_number},
    )
    await db.commit()
    return await get_supplier_return(db, actor.business_id, ret.id)


async def complete_supplier_return(
    db: AsyncSession,
    actor: User,
    return_id: uuid.UUID,
    *,
    idempotency_key: str,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierReturnResponse:
    endpoint = f"POST /api/v1/supplier-returns/{return_id}/complete"
    req_hash = _request_hash({"return_id": str(return_id)})
    cached = await _check_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
    )
    if cached is not None:
        return SupplierReturnResponse.model_validate(cached)

    ret = (
        await db.execute(
            select(SupplierReturn)
            .options(
                selectinload(SupplierReturn.supplier),
                selectinload(SupplierReturn.purchase).selectinload(Purchase.items),
                selectinload(SupplierReturn.items),
            )
            .where(SupplierReturn.id == return_id, SupplierReturn.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Supplier return not found.", code="SUPPLIER_RETURN_NOT_FOUND")
    if ret.status != str(SupplierReturnStatus.DRAFT):
        raise ConflictError(
            message=f"Cannot complete supplier return in status '{ret.status}'.",
            code="INVALID_RETURN_STATUS",
        )

    # Lock the purchase row to serialize concurrent returns against the same purchase
    purchase = (
        await db.execute(
            select(Purchase)
            .options(selectinload(Purchase.items))
            .where(Purchase.id == ret.purchase_id, Purchase.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one()

    po_items_by_id = {i.id: i for i in purchase.items}
    returned_map = await _get_completed_returned_qty_map(db, actor.business_id, purchase.id)

    stock_deductions: list[tuple[uuid.UUID, int, Decimal]] = []
    for ret_item in ret.items:
        po_item = po_items_by_id[ret_item.purchase_item_id]
        already_returned = returned_map.get(po_item.id, 0)
        returnable = po_item.received_quantity - already_returned
        if ret_item.quantity > returnable:
            raise ConflictError(
                message=(
                    f"Cannot return {ret_item.quantity} of '{ret_item.sku_snapshot}'. "
                    f"Remaining returnable quantity: {max(0, returnable)}."
                ),
                code="RETURN_QUANTITY_EXCEEDED",
            )
        stock_deductions.append(
            (ret_item.product_id, ret_item.quantity, ret_item.unit_cost_snapshot)
        )

    await inventory_service.deduct_stock_for_supplier_return(
        db,
        actor,
        supplier_return_id=ret.id,
        reason=f"Supplier return {ret.return_number} ({purchase.purchase_number})",
        items=stock_deductions,
        idempotency_key=idempotency_key,
    )

    ret.status = str(SupplierReturnStatus.COMPLETED)
    ret.credit_status = str(SupplierCreditStatus.PENDING_CONFIRMATION)
    ret.completed_by = actor.id
    ret.completed_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(ret, ["updated_at"])

    await record_audit_event(
        db,
        event_type="SUPPLIER_RETURN_COMPLETED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_return",
        entity_id=ret.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "return_number": ret.return_number,
            "purchase_number": purchase.purchase_number,
            "expected_credit_amount": str(ret.expected_credit_amount),
        },
    )

    resp = _to_return_response(ret)
    await _store_idempotency(
        db,
        business_id=actor.business_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        req_hash=req_hash,
        status_code=200,
        response_body=resp.model_dump(mode="json"),
    )
    await db.commit()
    return resp


async def cancel_supplier_return_draft(
    db: AsyncSession,
    actor: User,
    return_id: uuid.UUID,
    payload: SupplierReturnCancelRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierReturnResponse:
    ret = (
        await db.execute(
            select(SupplierReturn)
            .where(SupplierReturn.id == return_id, SupplierReturn.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Supplier return not found.", code="SUPPLIER_RETURN_NOT_FOUND")
    if ret.status != str(SupplierReturnStatus.DRAFT):
        raise ConflictError(
            message="Only DRAFT supplier returns can be cancelled.",
            code="INVALID_RETURN_STATUS",
        )

    ret.status = str(SupplierReturnStatus.CANCELLED)
    ret.cancelled_by = actor.id
    ret.cancelled_at = datetime.now(UTC)
    ret.cancellation_reason = payload.reason.strip()
    await db.flush()

    await record_audit_event(
        db,
        event_type="SUPPLIER_RETURN_CANCELLED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_return",
        entity_id=ret.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"return_number": ret.return_number, "reason": ret.cancellation_reason},
    )
    await db.commit()
    return await get_supplier_return(db, actor.business_id, ret.id)


async def confirm_supplier_return_credit(
    db: AsyncSession,
    actor: User,
    return_id: uuid.UUID,
    payload: SupplierReturnCreditDecisionRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> SupplierReturnResponse:
    ret = (
        await db.execute(
            select(SupplierReturn)
            .options(
                selectinload(SupplierReturn.supplier),
                selectinload(SupplierReturn.purchase),
                selectinload(SupplierReturn.items),
            )
            .where(SupplierReturn.id == return_id, SupplierReturn.business_id == actor.business_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Supplier return not found.", code="SUPPLIER_RETURN_NOT_FOUND")
    if ret.status != str(SupplierReturnStatus.COMPLETED):
        raise ConflictError(
            message="Credit decision can only be recorded for COMPLETED supplier returns.",
            code="INVALID_RETURN_STATUS",
        )
    if ret.credit_status != str(SupplierCreditStatus.PENDING_CONFIRMATION):
        raise ConflictError(
            message=f"Supplier credit already finalized with status '{ret.credit_status}'.",
            code="CREDIT_ALREADY_FINALIZED",
        )

    if payload.decision == "CONFIRMED":
        accepted = ret.expected_credit_amount
    elif payload.decision == "PARTIALLY_ACCEPTED":
        if payload.accepted_credit_amount is None:
            raise StockWiseError(
                message="accepted_credit_amount is required for PARTIALLY_ACCEPTED.",
                code="MISSING_ACCEPTED_CREDIT",
                status_code=400,
            )
        accepted = _q(payload.accepted_credit_amount)
        if accepted <= Decimal("0.00") or accepted >= ret.expected_credit_amount:
            raise StockWiseError(
                message=(
                    "For PARTIALLY_ACCEPTED, accepted_credit_amount must be > 0 and "
                    f"< expected_credit_amount ({ret.expected_credit_amount})."
                ),
                code="INVALID_ACCEPTED_CREDIT",
                status_code=400,
            )
        if not payload.reason or not payload.reason.strip():
            raise StockWiseError(
                message="Reason is required when partially accepting supplier credit.",
                code="REASON_REQUIRED",
                status_code=400,
            )
    else:  # REJECTED
        accepted = Decimal("0.00")
        if not payload.reason or not payload.reason.strip():
            raise StockWiseError(
                message="Reason is required when rejecting supplier credit.",
                code="REASON_REQUIRED",
                status_code=400,
            )

    if accepted > Decimal("0.00"):
        locked_purchase = (
            await db.execute(
                select(Purchase)
                .options(selectinload(Purchase.supplier), selectinload(Purchase.items))
                .where(
                    Purchase.id == ret.purchase_id,
                    Purchase.business_id == actor.business_id,
                )
                .with_for_update()
            )
        ).scalar_one()
        fin = await _compute_purchase_financials(db, actor.business_id, locked_purchase)
        if accepted > fin.outstanding_payable:
            raise ConflictError(
                message=(
                    f"Accepted credit {accepted} exceeds remaining eligible purchase payable "
                    f"{fin.outstanding_payable} (received: {fin.received_purchase_value}, "
                    f"accepted credits: {fin.accepted_supplier_credits}, "
                    f"allocated payments: {fin.payments_allocated})."
                ),
                code="CREDIT_EXCEEDS_ELIGIBLE_LIABILITY",
            )

    ret.credit_status = payload.decision
    ret.accepted_credit_amount = accepted
    ret.credit_reason = payload.reason.strip() if payload.reason else None
    ret.credit_confirmed_by = actor.id
    ret.credit_confirmed_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(ret, ["updated_at"])

    await record_audit_event(
        db,
        event_type="SUPPLIER_RETURN_CREDIT_DECISION",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="supplier_return",
        entity_id=ret.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={
            "return_number": ret.return_number,
            "decision": payload.decision,
            "expected_credit_amount": str(ret.expected_credit_amount),
            "accepted_credit_amount": str(accepted),
            "reason": ret.credit_reason,
        },
    )
    await db.commit()
    return _to_return_response(ret)


async def list_supplier_returns(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    supplier_id: uuid.UUID | None = None,
    purchase_id: uuid.UUID | None = None,
    status_filter: SupplierReturnStatus | None = None,
    credit_status_filter: SupplierCreditStatus | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[SupplierReturnResponse]:
    filters = [SupplierReturn.business_id == business_id]
    if supplier_id is not None:
        filters.append(SupplierReturn.supplier_id == supplier_id)
    if purchase_id is not None:
        filters.append(SupplierReturn.purchase_id == purchase_id)
    if status_filter is not None:
        filters.append(SupplierReturn.status == str(status_filter))
    if credit_status_filter is not None:
        filters.append(SupplierReturn.credit_status == str(credit_status_filter))

    total = int(
        (await db.execute(select(func.count(SupplierReturn.id)).where(*filters))).scalar_one()
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    rows = (
        (
            await db.execute(
                select(SupplierReturn)
                .options(
                    selectinload(SupplierReturn.supplier),
                    selectinload(SupplierReturn.purchase),
                    selectinload(SupplierReturn.items),
                )
                .where(*filters)
                .order_by(SupplierReturn.return_date.desc(), SupplierReturn.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse[SupplierReturnResponse](
        items=[_to_return_response(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_supplier_return(
    db: AsyncSession,
    business_id: uuid.UUID,
    return_id: uuid.UUID,
) -> SupplierReturnResponse:
    ret = (
        await db.execute(
            select(SupplierReturn)
            .options(
                selectinload(SupplierReturn.supplier),
                selectinload(SupplierReturn.purchase),
                selectinload(SupplierReturn.items),
            )
            .where(SupplierReturn.id == return_id, SupplierReturn.business_id == business_id)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Supplier return not found.", code="SUPPLIER_RETURN_NOT_FOUND")
    return _to_return_response(ret)
