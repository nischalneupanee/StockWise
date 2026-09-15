import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.customer import Customer
from app.models.sale import (
    Payment,
    Refund,
    RefundStatus,
    ReturnStatus,
    Sale,
    SaleReturn,
    SaleStatus,
)
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.customer import (
    CustomerCreateRequest,
    CustomerHistoryResponse,
    CustomerPurchaseHistoryItem,
    CustomerResponse,
    CustomerStatistics,
    CustomerUpdateRequest,
)
from app.services.audit_service import record_audit_event

_COMPLETED_SALE_STATUSES = (
    str(SaleStatus.COMPLETED),
    str(SaleStatus.PARTIALLY_RETURNED),
    str(SaleStatus.RETURNED),
)

_ALLOWED_SORT_COLUMNS = {
    "name": Customer.name,
    "created_at": Customer.created_at,
    "status": Customer.status,
}


async def _check_duplicate_contact(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    email: str | None,
    phone: str | None,
    exclude_id: uuid.UUID | None = None,
) -> None:
    if email is not None:
        stmt = select(Customer.id).where(
            Customer.business_id == business_id,
            func.lower(Customer.email) == email.lower(),
        )
        if exclude_id is not None:
            stmt = stmt.where(Customer.id != exclude_id)
        if (await db.execute(stmt)).scalar_one_or_none() is not None:
            raise ConflictError(
                message="A customer with this email already exists.",
                code="CUSTOMER_EMAIL_EXISTS",
            )

    if phone is not None:
        stmt = select(Customer.id).where(
            Customer.business_id == business_id,
            func.regexp_replace(Customer.phone, r"[\s().-]", "", "g") == phone,
        )
        if exclude_id is not None:
            stmt = stmt.where(Customer.id != exclude_id)
        if (await db.execute(stmt)).scalar_one_or_none() is not None:
            raise ConflictError(
                message="A customer with this phone number already exists.",
                code="CUSTOMER_PHONE_EXISTS",
            )


async def create_customer(
    db: AsyncSession,
    actor: User,
    payload: CustomerCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CustomerResponse:
    await _check_duplicate_contact(
        db,
        actor.business_id,
        email=payload.email,
        phone=payload.phone,
    )

    customer = Customer(
        business_id=actor.business_id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        address=payload.address,
        notes=payload.notes,
        is_walk_in=False,
        status=str(EntityStatus.ACTIVE),
    )
    db.add(customer)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            message="Customer with duplicate email or phone already exists.",
            code="CUSTOMER_DUPLICATE",
        ) from exc

    await record_audit_event(
        db,
        event_type="CUSTOMER_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="customer",
        entity_id=customer.id,
        metadata={"name": customer.name},
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(customer)
    return CustomerResponse.model_validate(customer)


async def list_customers(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    search: str | None = None,
    status: EntityStatus | None = None,
    sort_by: str = "name",
    sort_order: str = "asc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[CustomerResponse]:
    filters = [Customer.business_id == business_id]
    if status is not None:
        filters.append(Customer.status == str(status))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Customer.name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.phone.ilike(pattern),
            )
        )

    total = int((await db.execute(select(func.count(Customer.id)).where(*filters))).scalar_one())
    total_pages = max(1, math.ceil(total / page_size))

    sort_col = _ALLOWED_SORT_COLUMNS.get(sort_by, Customer.name)
    order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()

    stmt = (
        select(Customer)
        .where(*filters)
        .order_by(Customer.is_walk_in.desc(), order_expr, Customer.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return PaginatedResponse[CustomerResponse](
        items=[CustomerResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_customer(
    db: AsyncSession,
    business_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> Customer:
    customer = (
        await db.execute(
            select(Customer).where(
                Customer.id == customer_id,
                Customer.business_id == business_id,
            )
        )
    ).scalar_one_or_none()
    if customer is None:
        raise NotFoundError(message="Customer not found.", code="CUSTOMER_NOT_FOUND")
    return customer


async def update_customer(
    db: AsyncSession,
    actor: User,
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CustomerResponse:
    customer = await get_customer(db, actor.business_id, customer_id)
    if customer.is_walk_in and payload.name is not None and payload.name != customer.name:
        raise ConflictError(
            message="The system Walk-in Customer cannot be renamed.",
            code="WALK_IN_CUSTOMER_PROTECTED",
        )

    updates = payload.model_dump(exclude_unset=True)
    next_email = updates.get("email", customer.email)
    next_phone = updates.get("phone", customer.phone)
    await _check_duplicate_contact(
        db,
        actor.business_id,
        email=next_email,
        phone=next_phone,
        exclude_id=customer.id,
    )

    for field, value in updates.items():
        setattr(customer, field, value)

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            message="Customer with duplicate email or phone already exists.",
            code="CUSTOMER_DUPLICATE",
        ) from exc

    await record_audit_event(
        db,
        event_type="CUSTOMER_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="customer",
        entity_id=customer.id,
        metadata={"updated_fields": sorted(updates.keys())},
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(customer)
    return CustomerResponse.model_validate(customer)


async def update_customer_status(
    db: AsyncSession,
    actor: User,
    customer_id: uuid.UUID,
    new_status: EntityStatus,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CustomerResponse:
    customer = await get_customer(db, actor.business_id, customer_id)
    if customer.is_walk_in and new_status == EntityStatus.ARCHIVED:
        raise ConflictError(
            message="The system Walk-in Customer cannot be archived.",
            code="WALK_IN_CUSTOMER_PROTECTED",
        )

    customer.status = str(new_status)
    customer.archived_at = datetime.now(UTC) if new_status == EntityStatus.ARCHIVED else None

    await record_audit_event(
        db,
        event_type="CUSTOMER_STATUS_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="customer",
        entity_id=customer.id,
        metadata={"status": customer.status},
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(customer)
    return CustomerResponse.model_validate(customer)


async def get_customer_history(
    db: AsyncSession,
    business_id: uuid.UUID,
    customer_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
) -> CustomerHistoryResponse:
    customer = await get_customer(db, business_id, customer_id)
    customer_sale_filter = (
        or_(Sale.customer_id == customer.id, Sale.customer_id.is_(None))
        if customer.is_walk_in
        else (Sale.customer_id == customer.id)
    )

    # 1. Completed sales aggregates (excludes DRAFT and CANCELLED)
    sales_agg = (
        await db.execute(
            select(
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
                func.max(Sale.completed_at),
            ).where(
                Sale.business_id == business_id,
                customer_sale_filter,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
            )
        )
    ).one()
    completed_count = int(sales_agg[0])
    gross_sales_total = Decimal(sales_agg[1]).quantize(Decimal("0.01"))
    last_purchase_at = sales_agg[2]

    # 2. Accepted returns for this customer's completed/returned sales
    returns_total_raw = (
        await db.execute(
            select(func.coalesce(func.sum(SaleReturn.refund_amount), Decimal("0.00")))
            .join(Sale, SaleReturn.sale_id == Sale.id)
            .where(
                Sale.business_id == business_id,
                customer_sale_filter,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                SaleReturn.status == str(ReturnStatus.ACCEPTED),
            )
        )
    ).scalar_one()
    accepted_returns_total = Decimal(returns_total_raw).quantize(Decimal("0.01"))
    net_sales_total = max(Decimal("0.00"), gross_sales_total - accepted_returns_total).quantize(
        Decimal("0.01")
    )
    average_order_value = (
        (net_sales_total / completed_count).quantize(Decimal("0.01"))
        if completed_count > 0
        else Decimal("0.00")
    )

    # 3. Payments collected and refunds recorded on this customer's sales
    payments_total_raw = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), Decimal("0.00")))
            .join(Sale, Payment.sale_id == Sale.id)
            .where(
                Sale.business_id == business_id,
                customer_sale_filter,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
            )
        )
    ).scalar_one()
    payments_collected_total = Decimal(payments_total_raw).quantize(Decimal("0.01"))

    refunds_total_raw = (
        await db.execute(
            select(func.coalesce(func.sum(Refund.amount), Decimal("0.00")))
            .join(Sale, Refund.sale_id == Sale.id)
            .where(
                Sale.business_id == business_id,
                customer_sale_filter,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Refund.status == str(RefundStatus.COMPLETED),
            )
        )
    ).scalar_one()
    refunds_recorded_total = Decimal(refunds_total_raw).quantize(Decimal("0.01"))

    outstanding_raw = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        func.greatest(
                            Decimal("0.00"),
                            Sale.grand_total - Sale.amount_paid,
                        )
                    ),
                    Decimal("0.00"),
                )
            ).where(
                Sale.business_id == business_id,
                customer_sale_filter,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
            )
        )
    ).scalar_one()
    outstanding_balance_total = Decimal(outstanding_raw).quantize(Decimal("0.01"))

    # 4. Paginated purchase history (all finalized/cancelled sales, excluding DRAFT)
    history_filter = (
        Sale.business_id == business_id,
        customer_sale_filter,
        Sale.status != str(SaleStatus.DRAFT),
    )
    history_total = int(
        (await db.execute(select(func.count(Sale.id)).where(*history_filter))).scalar_one()
    )
    total_pages = max(1, math.ceil(history_total / page_size))

    sales_rows = (
        (
            await db.execute(
                select(Sale)
                .where(*history_filter)
                .order_by(Sale.completed_at.desc().nullslast(), Sale.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )

    recent_items = [
        CustomerPurchaseHistoryItem(
            id=s.id,
            invoice_number=s.invoice_number,
            status=s.status,
            payment_status=s.payment_status,
            grand_total=s.grand_total,
            amount_paid=s.amount_paid,
            amount_refunded=s.amount_refunded,
            outstanding_balance=max(Decimal("0.00"), s.grand_total - s.amount_paid),
            completed_at=s.completed_at,
            created_at=s.created_at,
        )
        for s in sales_rows
    ]

    return CustomerHistoryResponse(
        customer=CustomerResponse.model_validate(customer),
        statistics=CustomerStatistics(
            total_completed_sales=completed_count,
            gross_sales_total=gross_sales_total,
            accepted_returns_total=accepted_returns_total,
            net_sales_total=net_sales_total,
            average_order_value=average_order_value,
            payments_collected_total=payments_collected_total,
            refunds_recorded_total=refunds_recorded_total,
            outstanding_balance_total=outstanding_balance_total,
            last_purchase_at=last_purchase_at,
        ),
        recent_sales=PaginatedResponse[CustomerPurchaseHistoryItem](
            items=recent_items,
            total=history_total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
    )
