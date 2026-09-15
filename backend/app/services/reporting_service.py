import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business import BusinessSetting
from app.models.category import Category
from app.models.customer import Customer
from app.models.inventory import InventoryMovement, MovementType
from app.models.product import Product
from app.models.purchase import (
    Purchase,
    PurchaseItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseStatus,
)
from app.models.sale import Payment, Refund, Sale, SaleItem, SaleReturn, SaleStatus
from app.models.supplier import Supplier
from app.schemas.category import EntityStatus
from app.schemas.reporting import (
    CategoryValuationItem,
    CustomerAnalyticsItem,
    CustomerReportResponse,
    DashboardCustomerKPIs,
    DashboardFinancialKPIs,
    DashboardOverviewResponse,
    DashboardPurchasingKPIs,
    DashboardSalesKPIs,
    DateRangeMeta,
    InventoryReportProductItem,
    InventoryReportResponse,
    MovementPeriodSummary,
    ProductAnalyticsItem,
    ProductReportResponse,
    PurchaseBySupplierItem,
    PurchaseReceivedByProductItem,
    PurchaseReportResponse,
    PurchaseTrendPoint,
    ReportGroupBy,
    SalesByCategoryItem,
    SalesByCustomerItem,
    SalesByPaymentMethodItem,
    SalesReportResponse,
    SalesTimeSeriesPoint,
    TopProductSalesItem,
)
from app.services import inventory_service
from app.utils.date_range import (
    DatePreset,
    ResolvedDateRange,
    pct_change,
    resolve_date_range,
)

_COMPLETED_SALE_STATUSES = (
    str(SaleStatus.COMPLETED),
    str(SaleStatus.PARTIALLY_RETURNED),
    str(SaleStatus.RETURNED),
)


def _money(val: Decimal | int | float) -> Decimal:
    return Decimal(val).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _get_business_timezone(db: AsyncSession, business_id: uuid.UUID) -> str:
    tz = (
        await db.execute(
            select(BusinessSetting.timezone).where(
                BusinessSetting.business_id == business_id
            )
        )
    ).scalar_one_or_none()
    return tz or "Asia/Kathmandu"


async def _resolve_period(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset,
    start_date: date | None,
    end_date: date | None,
) -> tuple[ResolvedDateRange, DateRangeMeta, str]:
    tz_name = await _get_business_timezone(db, business_id)
    resolved = resolve_date_range(
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        timezone_name=tz_name,
    )
    meta = DateRangeMeta(
        preset=str(resolved.preset),
        start_date=resolved.start_date,
        end_date=resolved.end_date,
        timezone=tz_name,
        prev_start_date=resolved.prev_start_date,
        prev_end_date=resolved.prev_end_date,
    )
    return resolved, meta, tz_name


async def _sales_agg_for_window(
    db: AsyncSession, business_id: uuid.UUID, start_utc, end_utc
) -> tuple[int, Decimal, Decimal, Decimal, Decimal, Decimal]:
    row = (
        await db.execute(
            select(
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.subtotal), Decimal("0.00")),
                func.coalesce(func.sum(Sale.discount_amount), Decimal("0.00")),
                func.coalesce(func.sum(Sale.tax_amount), Decimal("0.00")),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            ).where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= start_utc,
                Sale.completed_at <= end_utc,
            )
        )
    ).one()

    returns_val = Decimal(
        (
            await db.execute(
                select(
                    func.coalesce(func.sum(SaleReturn.refund_amount), Decimal("0.00"))
                ).where(
                    SaleReturn.business_id == business_id,
                    SaleReturn.processed_at >= start_utc,
                    SaleReturn.processed_at <= end_utc,
                )
            )
        ).scalar_one()
    )

    return (
        int(row[0]),
        _money(row[1]),
        _money(row[2]),
        _money(row[3]),
        _money(row[4]),
        _money(returns_val),
    )


async def get_dashboard_overview(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
) -> DashboardOverviewResponse:
    period, meta, _ = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    # 1. Sales KPIs + previous period comparison
    cnt, _, _, _, gross, returns_val = await _sales_agg_for_window(
        db, business_id, period.start_utc, period.end_utc
    )
    net_sales = _money(gross - returns_val)
    aov = _money(net_sales / Decimal(cnt)) if cnt > 0 else Decimal("0.00")

    _, _, _, _, prev_gross, prev_ret = await _sales_agg_for_window(
        db, business_id, period.prev_start_utc, period.prev_end_utc
    )
    prev_net = _money(prev_gross - prev_ret)

    sales_kpis = DashboardSalesKPIs(
        gross_sales=gross,
        accepted_returns=returns_val,
        net_sales=net_sales,
        completed_sales_count=cnt,
        average_order_value=aov,
        prev_net_sales=prev_net,
        net_sales_change_pct=pct_change(net_sales, prev_net),
    )

    # 2. Inventory KPIs (reuse InventoryService summary)
    inv_summary = await inventory_service.get_inventory_summary(db, business_id)

    # 3. Purchasing KPIs in period
    po_row = (
        await db.execute(
            select(
                func.count(Purchase.id),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                Purchase.status.in_(
                                    [
                                        str(PurchaseStatus.ORDERED),
                                        str(PurchaseStatus.PARTIALLY_RECEIVED),
                                        str(PurchaseStatus.RECEIVED),
                                    ]
                                ),
                                Purchase.grand_total,
                            ),
                            else_=Decimal("0.00"),
                        )
                    ),
                    Decimal("0.00"),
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
            ).where(
                Purchase.business_id == business_id,
                Purchase.order_date >= period.start_date,
                Purchase.order_date <= period.end_date,
            )
        )
    ).one()

    recv_val = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(PurchaseReceipt.total_received_value), Decimal("0.00")
                    )
                ).where(
                    PurchaseReceipt.business_id == business_id,
                    PurchaseReceipt.received_date >= period.start_date,
                    PurchaseReceipt.received_date <= period.end_date,
                )
            )
        ).scalar_one()
    )

    outstanding_po_val = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            (PurchaseItem.ordered_quantity - PurchaseItem.received_quantity)
                            * PurchaseItem.unit_cost
                        ),
                        Decimal("0.00"),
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

    purchasing_kpis = DashboardPurchasingKPIs(
        total_purchases=int(po_row[0]),
        ordered_value=_money(po_row[1]),
        received_value=recv_val,
        outstanding_value=outstanding_po_val,
        partially_received_count=int(po_row[2]),
    )

    # 4. Customer KPIs
    total_active_cust = int(
        (
            await db.execute(
                select(func.count(Customer.id)).where(
                    Customer.business_id == business_id,
                    Customer.status == "active",
                )
            )
        ).scalar_one()
    )
    new_cust = int(
        (
            await db.execute(
                select(func.count(Customer.id)).where(
                    Customer.business_id == business_id,
                    Customer.is_walk_in.is_(False),
                    Customer.created_at >= period.start_utc,
                    Customer.created_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )
    # Returning customers: non-walk-in customers who purchased in this period and have >= 2 completed sales total
    ret_subq = (
        select(Sale.customer_id)
        .where(
            Sale.business_id == business_id,
            Sale.customer_id.is_not(None),
            Sale.status.in_(_COMPLETED_SALE_STATUSES),
            Sale.completed_at <= period.end_utc,
        )
        .group_by(Sale.customer_id)
        .having(func.count(Sale.id) >= 2)
        .subquery()
    )
    returning_cust = int(
        (
            await db.execute(
                select(func.count(func.distinct(Sale.customer_id)))
                .join(Customer, Sale.customer_id == Customer.id)
                .where(
                    Sale.business_id == business_id,
                    Customer.is_walk_in.is_(False),
                    Sale.status.in_(_COMPLETED_SALE_STATUSES),
                    Sale.completed_at >= period.start_utc,
                    Sale.completed_at <= period.end_utc,
                    Sale.customer_id.in_(select(ret_subq.c.customer_id)),
                )
            )
        ).scalar_one()
    )

    customer_kpis = DashboardCustomerKPIs(
        total_active_customers=total_active_cust,
        new_customers=new_cust,
        returning_customers=returning_cust,
    )

    # 5. Financial KPIs (separate queries for payments, refunds, receivables)
    payments_collected = _money(
        (
            await db.execute(
                select(func.coalesce(func.sum(Payment.amount), Decimal("0.00"))).where(
                    Payment.business_id == business_id,
                    Payment.paid_at >= period.start_utc,
                    Payment.paid_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )
    refunds_recorded = _money(
        (
            await db.execute(
                select(func.coalesce(func.sum(Refund.amount), Decimal("0.00"))).where(
                    Refund.business_id == business_id,
                    Refund.refunded_at >= period.start_utc,
                    Refund.refunded_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )
    outstanding_receivables = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    Sale.grand_total > Sale.amount_paid,
                                    Sale.grand_total - Sale.amount_paid,
                                ),
                                else_=Decimal("0.00"),
                            )
                        ),
                        Decimal("0.00"),
                    )
                ).where(
                    Sale.business_id == business_id,
                    Sale.status.in_(_COMPLETED_SALE_STATUSES),
                )
            )
        ).scalar_one()
    )

    financial_kpis = DashboardFinancialKPIs(
        payments_collected=payments_collected,
        refunds_recorded=refunds_recorded,
        net_collected=_money(payments_collected - refunds_recorded),
        outstanding_receivables=outstanding_receivables,
    )

    return DashboardOverviewResponse(
        period=meta,
        sales=sales_kpis,
        inventory=inv_summary,
        purchasing=purchasing_kpis,
        customers=customer_kpis,
        financial=financial_kpis,
    )


async def get_sales_report(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
    group_by: ReportGroupBy = ReportGroupBy.DAY,
) -> SalesReportResponse:
    period, meta, tz_name = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    cnt, subtotal, discounts, taxes, gross, returns_val = await _sales_agg_for_window(
        db, business_id, period.start_utc, period.end_utc
    )
    net_sales = _money(gross - returns_val)
    aov = _money(net_sales / Decimal(cnt)) if cnt > 0 else Decimal("0.00")

    payments_collected = _money(
        (
            await db.execute(
                select(func.coalesce(func.sum(Payment.amount), Decimal("0.00"))).where(
                    Payment.business_id == business_id,
                    Payment.paid_at >= period.start_utc,
                    Payment.paid_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )
    refunds_recorded = _money(
        (
            await db.execute(
                select(func.coalesce(func.sum(Refund.amount), Decimal("0.00"))).where(
                    Refund.business_id == business_id,
                    Refund.refunded_at >= period.start_utc,
                    Refund.refunded_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )
    outstanding_receivables = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    Sale.grand_total > Sale.amount_paid,
                                    Sale.grand_total - Sale.amount_paid,
                                ),
                                else_=Decimal("0.00"),
                            )
                        ),
                        Decimal("0.00"),
                    )
                ).where(
                    Sale.business_id == business_id,
                    Sale.status.in_(_COMPLETED_SALE_STATUSES),
                )
            )
        ).scalar_one()
    )

    # Time-series in business timezone
    bucket_expr = func.date(
        func.date_trunc(
            str(group_by),
            func.timezone(literal(tz_name), Sale.completed_at),
        )
    )
    ts_rows = (
        await db.execute(
            select(
                bucket_expr.label("bucket"),
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
                func.coalesce(func.sum(Sale.discount_amount), Decimal("0.00")),
                func.coalesce(func.sum(Sale.tax_amount), Decimal("0.00")),
            )
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(bucket_expr)
            .order_by(bucket_expr.asc())
        )
    ).all()
    time_series = [
        SalesTimeSeriesPoint(
            bucket_date=r[0],
            transactions_count=int(r[1]),
            gross_sales=_money(r[2]),
            discounts=_money(r[3]),
            taxes=_money(r[4]),
        )
        for r in ts_rows
    ]

    # By payment method (from Payment table)
    pm_rows = (
        await db.execute(
            select(
                Payment.payment_method,
                func.count(Payment.id),
                func.coalesce(func.sum(Payment.amount), Decimal("0.00")),
            )
            .where(
                Payment.business_id == business_id,
                Payment.paid_at >= period.start_utc,
                Payment.paid_at <= period.end_utc,
            )
            .group_by(Payment.payment_method)
            .order_by(func.sum(Payment.amount).desc())
        )
    ).all()
    by_payment_method = [
        SalesByPaymentMethodItem(
            payment_method=r[0],
            transactions_count=int(r[1]),
            amount_collected=_money(r[2]),
        )
        for r in pm_rows
    ]

    # By payment status
    ps_rows = (
        await db.execute(
            select(Sale.payment_status, func.count(Sale.id))
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(Sale.payment_status)
        )
    ).all()
    by_payment_status = {r[0]: int(r[1]) for r in ps_rows}

    # Top products by quantity & revenue (using SaleItem snapshots)
    prod_base = (
        select(
            SaleItem.product_id,
            func.max(SaleItem.sku_snapshot),
            func.max(SaleItem.product_name_snapshot),
            func.coalesce(func.sum(SaleItem.quantity), 0).label("qty"),
            func.coalesce(func.sum(SaleItem.line_total), Decimal("0.00")).label("rev"),
        )
        .join(Sale, SaleItem.sale_id == Sale.id)
        .where(
            Sale.business_id == business_id,
            Sale.status.in_(_COMPLETED_SALE_STATUSES),
            Sale.completed_at >= period.start_utc,
            Sale.completed_at <= period.end_utc,
        )
        .group_by(SaleItem.product_id)
    )
    top_qty_rows = (
        await db.execute(prod_base.order_by(func.sum(SaleItem.quantity).desc()).limit(10))
    ).all()
    top_rev_rows = (
        await db.execute(prod_base.order_by(func.sum(SaleItem.line_total).desc()).limit(10))
    ).all()

    top_by_qty = [
        TopProductSalesItem(
            product_id=r[0],
            sku=r[1],
            product_name=r[2],
            quantity_sold=int(r[3]),
            revenue=_money(r[4]),
        )
        for r in top_qty_rows
    ]
    top_by_rev = [
        TopProductSalesItem(
            product_id=r[0],
            sku=r[1],
            product_name=r[2],
            quantity_sold=int(r[3]),
            revenue=_money(r[4]),
        )
        for r in top_rev_rows
    ]

    # By category
    cat_rows = (
        await db.execute(
            select(
                Category.id,
                func.coalesce(Category.name, "Uncategorized"),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.line_total), Decimal("0.00")),
            )
            .join(Sale, SaleItem.sale_id == Sale.id)
            .join(Product, SaleItem.product_id == Product.id)
            .outerjoin(Category, Product.category_id == Category.id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(Category.id, Category.name)
            .order_by(func.sum(SaleItem.line_total).desc())
        )
    ).all()
    by_category = [
        SalesByCategoryItem(
            category_id=r[0],
            category_name=r[1],
            quantity_sold=int(r[2]),
            revenue=_money(r[3]),
        )
        for r in cat_rows
    ]

    # By customer
    cust_rows = (
        await db.execute(
            select(
                Sale.customer_id,
                func.coalesce(Customer.name, "Walk-in Customer"),
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            )
            .outerjoin(Customer, Sale.customer_id == Customer.id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(Sale.customer_id, Customer.name)
            .order_by(func.sum(Sale.grand_total).desc())
            .limit(20)
        )
    ).all()
    by_customer = [
        SalesByCustomerItem(
            customer_id=r[0],
            customer_name=r[1],
            orders_count=int(r[2]),
            gross_sales=_money(r[3]),
        )
        for r in cust_rows
    ]

    return SalesReportResponse(
        period=meta,
        group_by=group_by,
        transactions_count=cnt,
        subtotal=subtotal,
        discounts=discounts,
        taxes=taxes,
        gross_sales=gross,
        accepted_returns=returns_val,
        net_sales=net_sales,
        average_order_value=aov,
        payments_collected=payments_collected,
        refunds_recorded=refunds_recorded,
        outstanding_receivables=outstanding_receivables,
        time_series=time_series,
        by_payment_method=by_payment_method,
        by_payment_status=by_payment_status,
        top_products_by_quantity=top_by_qty,
        top_products_by_revenue=top_by_rev,
        by_category=by_category,
        by_customer=by_customer,
    )


async def get_inventory_report(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
) -> InventoryReportResponse:
    period, meta, _ = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    summary = await inventory_service.get_inventory_summary(db, business_id)

    archived_count = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.business_id == business_id,
                    Product.status == str(EntityStatus.ARCHIVED),
                )
            )
        ).scalar_one()
    )
    zero_cost_stocked = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.business_id == business_id,
                    Product.status == str(EntityStatus.ACTIVE),
                    Product.current_stock > 0,
                    Product.purchase_price == Decimal("0.00"),
                )
            )
        ).scalar_one()
    )

    # Movement summary in period
    mov_row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryMovement.movement_type.in_(
                                    [
                                        str(MovementType.PURCHASE_RECEIPT),
                                        str(MovementType.OPENING_STOCK),
                                        str(MovementType.STOCK_IN),
                                    ]
                                ),
                                InventoryMovement.quantity_change,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryMovement.movement_type == str(MovementType.SALE),
                                -InventoryMovement.quantity_change,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryMovement.movement_type == str(MovementType.SALE_RETURN),
                                InventoryMovement.quantity_change,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryMovement.movement_type.in_(
                                    [
                                        str(MovementType.ADJUSTMENT_IN),
                                        str(MovementType.ADJUSTMENT_OUT),
                                    ]
                                ),
                                InventoryMovement.quantity_change,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(
                InventoryMovement.business_id == business_id,
                InventoryMovement.created_at >= period.start_utc,
                InventoryMovement.created_at <= period.end_utc,
            )
        )
    ).one()

    movement_summary = MovementPeriodSummary(
        received_units=int(mov_row[0]),
        sold_units=int(mov_row[1]),
        returned_units=int(mov_row[2]),
        adjusted_net_units=int(mov_row[3]),
    )

    # Valuation by category
    cat_val_rows = (
        await db.execute(
            select(
                Category.id,
                func.coalesce(Category.name, "Uncategorized"),
                func.count(Product.id),
                func.coalesce(func.sum(Product.current_stock), 0),
                func.coalesce(
                    func.sum(Product.current_stock * Product.purchase_price),
                    Decimal("0.00"),
                ),
                func.coalesce(
                    func.sum(Product.current_stock * Product.selling_price),
                    Decimal("0.00"),
                ),
            )
            .outerjoin(Category, Product.category_id == Category.id)
            .where(
                Product.business_id == business_id,
                Product.status == str(EntityStatus.ACTIVE),
            )
            .group_by(Category.id, Category.name)
            .order_by(func.sum(Product.current_stock * Product.purchase_price).desc())
        )
    ).all()
    by_category = [
        CategoryValuationItem(
            category_id=r[0],
            category_name=r[1],
            product_count=int(r[2]),
            total_units=int(r[3]),
            valuation_cost=_money(r[4]),
            estimated_retail_value=_money(r[5]),
        )
        for r in cat_val_rows
    ]

    # Active product list
    prod_rows = (
        await db.execute(
            select(
                Product.id,
                Product.sku,
                Product.name,
                Category.name,
                Product.current_stock,
                Product.min_stock_threshold,
                Product.purchase_price,
                Product.selling_price,
            )
            .outerjoin(Category, Product.category_id == Category.id)
            .where(
                Product.business_id == business_id,
                Product.status == str(EntityStatus.ACTIVE),
            )
            .order_by(Product.name.asc())
        )
    ).all()

    moved_in_period_subq = (
        select(InventoryMovement.product_id)
        .where(
            InventoryMovement.business_id == business_id,
            InventoryMovement.created_at >= period.start_utc,
            InventoryMovement.created_at <= period.end_utc,
        )
        .distinct()
        .subquery()
    )
    moved_ids = {
        r[0]
        for r in (await db.execute(select(moved_in_period_subq.c.product_id))).all()
    }

    products_list: list[InventoryReportProductItem] = []
    low_stock_list: list[InventoryReportProductItem] = []
    out_of_stock_list: list[InventoryReportProductItem] = []
    no_movement_list: list[InventoryReportProductItem] = []

    for r in prod_rows:
        stock_status = inventory_service.compute_stock_status(r[4], r[5])
        item = InventoryReportProductItem(
            product_id=r[0],
            sku=r[1],
            name=r[2],
            category_name=r[3],
            current_stock=r[4],
            min_stock_threshold=r[5],
            purchase_price=_money(r[6]),
            selling_price=_money(r[7]),
            valuation_cost=_money(Decimal(r[4]) * r[6]),
            stock_status=stock_status,
        )
        products_list.append(item)
        if stock_status == "low_stock":
            low_stock_list.append(item)
        elif stock_status == "out_of_stock":
            out_of_stock_list.append(item)
        if r[0] not in moved_ids:
            no_movement_list.append(item)

    return InventoryReportResponse(
        period=meta,
        summary=summary,
        archived_products_count=archived_count,
        zero_cost_stocked_products_count=zero_cost_stocked,
        movement_summary=movement_summary,
        by_category=by_category,
        low_stock_products=low_stock_list,
        out_of_stock_products=out_of_stock_list,
        no_recent_movement_products=no_movement_list,
        products=products_list,
    )


async def get_purchase_report(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
) -> PurchaseReportResponse:
    period, meta, _ = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    po_rows = (
        await db.execute(
            select(Purchase.status, func.count(Purchase.id), func.coalesce(func.sum(Purchase.grand_total), Decimal("0.00")))
            .where(
                Purchase.business_id == business_id,
                Purchase.order_date >= period.start_date,
                Purchase.order_date <= period.end_date,
            )
            .group_by(Purchase.status)
        )
    ).all()

    by_status: dict[str, int] = {}
    total_count = 0
    ordered_value = Decimal("0.00")
    for st, cnt, val in po_rows:
        by_status[st] = int(cnt)
        total_count += int(cnt)
        if st in {
            str(PurchaseStatus.ORDERED),
            str(PurchaseStatus.PARTIALLY_RECEIVED),
            str(PurchaseStatus.RECEIVED),
        }:
            ordered_value += Decimal(val)

    received_value = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(PurchaseReceipt.total_received_value), Decimal("0.00")
                    )
                ).where(
                    PurchaseReceipt.business_id == business_id,
                    PurchaseReceipt.received_date >= period.start_date,
                    PurchaseReceipt.received_date <= period.end_date,
                )
            )
        ).scalar_one()
    )

    outstanding_value = _money(
        (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            (PurchaseItem.ordered_quantity - PurchaseItem.received_quantity)
                            * PurchaseItem.unit_cost
                        ),
                        Decimal("0.00"),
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

    # By supplier (separate subqueries for ordered & received so neither multiplies rows)
    sup_ord_rows = (
        await db.execute(
            select(
                Supplier.id,
                Supplier.name,
                func.count(Purchase.id),
                func.coalesce(func.sum(Purchase.grand_total), Decimal("0.00")),
            )
            .join(Purchase, Purchase.supplier_id == Supplier.id)
            .where(
                Purchase.business_id == business_id,
                Purchase.status.in_(
                    [
                        str(PurchaseStatus.ORDERED),
                        str(PurchaseStatus.PARTIALLY_RECEIVED),
                        str(PurchaseStatus.RECEIVED),
                    ]
                ),
                Purchase.order_date >= period.start_date,
                Purchase.order_date <= period.end_date,
            )
            .group_by(Supplier.id, Supplier.name)
        )
    ).all()

    sup_recv_rows = (
        await db.execute(
            select(
                Purchase.supplier_id,
                func.coalesce(
                    func.sum(PurchaseReceipt.total_received_value), Decimal("0.00")
                ),
            )
            .join(Purchase, PurchaseReceipt.purchase_id == Purchase.id)
            .where(
                PurchaseReceipt.business_id == business_id,
                PurchaseReceipt.received_date >= period.start_date,
                PurchaseReceipt.received_date <= period.end_date,
            )
            .group_by(Purchase.supplier_id)
        )
    ).all()
    recv_by_sup = {r[0]: _money(r[1]) for r in sup_recv_rows}

    by_supplier = [
        PurchaseBySupplierItem(
            supplier_id=r[0],
            supplier_name=r[1],
            purchase_count=int(r[2]),
            ordered_value=_money(r[3]),
            received_value=recv_by_sup.get(r[0], Decimal("0.00")),
        )
        for r in sup_ord_rows
    ]
    by_supplier.sort(key=lambda x: x.ordered_value, reverse=True)

    # Received quantities by product
    recv_prod_rows = (
        await db.execute(
            select(
                PurchaseReceiptItem.product_id,
                func.max(PurchaseItem.sku_snapshot),
                func.max(PurchaseItem.product_name_snapshot),
                func.coalesce(func.sum(PurchaseReceiptItem.received_quantity), 0),
                func.coalesce(func.sum(PurchaseReceiptItem.line_total), Decimal("0.00")),
            )
            .join(PurchaseReceipt, PurchaseReceiptItem.receipt_id == PurchaseReceipt.id)
            .join(PurchaseItem, PurchaseReceiptItem.purchase_item_id == PurchaseItem.id)
            .where(
                PurchaseReceipt.business_id == business_id,
                PurchaseReceipt.received_date >= period.start_date,
                PurchaseReceipt.received_date <= period.end_date,
            )
            .group_by(PurchaseReceiptItem.product_id)
            .order_by(func.sum(PurchaseReceiptItem.line_total).desc())
        )
    ).all()
    received_by_product = [
        PurchaseReceivedByProductItem(
            product_id=r[0],
            sku=r[1],
            product_name=r[2],
            received_quantity=int(r[3]),
            received_value=_money(r[4]),
        )
        for r in recv_prod_rows
    ]

    # Trends by order_date
    trend_rows = (
        await db.execute(
            select(
                Purchase.order_date,
                func.count(Purchase.id),
                func.coalesce(func.sum(Purchase.grand_total), Decimal("0.00")),
            )
            .where(
                Purchase.business_id == business_id,
                Purchase.status != str(PurchaseStatus.CANCELLED),
                Purchase.order_date >= period.start_date,
                Purchase.order_date <= period.end_date,
            )
            .group_by(Purchase.order_date)
            .order_by(Purchase.order_date.asc())
        )
    ).all()
    trends = [
        PurchaseTrendPoint(
            order_date=r[0],
            purchase_count=int(r[1]),
            ordered_value=_money(r[2]),
        )
        for r in trend_rows
    ]

    return PurchaseReportResponse(
        period=meta,
        purchase_count=total_count,
        ordered_value=_money(ordered_value),
        received_value=received_value,
        outstanding_value=outstanding_value,
        partially_received_count=by_status.get(str(PurchaseStatus.PARTIALLY_RECEIVED), 0),
        cancelled_count=by_status.get(str(PurchaseStatus.CANCELLED), 0),
        by_status=by_status,
        by_supplier=by_supplier,
        received_by_product=received_by_product,
        trends=trends,
    )


async def get_product_report(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
) -> ProductReportResponse:
    period, meta, _ = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    sales_subq = (
        select(
            SaleItem.product_id.label("pid"),
            func.coalesce(func.sum(SaleItem.quantity), 0).label("qty_sold"),
            func.coalesce(func.sum(SaleItem.line_total), Decimal("0.00")).label("rev"),
        )
        .join(Sale, SaleItem.sale_id == Sale.id)
        .where(
            Sale.business_id == business_id,
            Sale.status.in_(_COMPLETED_SALE_STATUSES),
            Sale.completed_at >= period.start_utc,
            Sale.completed_at <= period.end_utc,
        )
        .group_by(SaleItem.product_id)
        .subquery()
    )

    rows = (
        await db.execute(
            select(
                Product.id,
                Product.sku,
                Product.name,
                Category.name,
                Product.current_stock,
                Product.min_stock_threshold,
                func.coalesce(sales_subq.c.qty_sold, 0),
                func.coalesce(sales_subq.c.rev, Decimal("0.00")),
            )
            .outerjoin(Category, Product.category_id == Category.id)
            .outerjoin(sales_subq, Product.id == sales_subq.c.pid)
            .where(
                Product.business_id == business_id,
                Product.status == str(EntityStatus.ACTIVE),
            )
        )
    ).all()

    items = [
        ProductAnalyticsItem(
            product_id=r[0],
            sku=r[1],
            name=r[2],
            category_name=r[3],
            current_stock=int(r[4]),
            min_stock_threshold=int(r[5]),
            quantity_sold=int(r[6]),
            revenue=_money(r[7]),
        )
        for r in rows
    ]

    sold_items = [i for i in items if i.quantity_sold > 0]
    best_selling = sorted(sold_items, key=lambda x: x.revenue, reverse=True)[:10]
    slow_moving = sorted(sold_items, key=lambda x: x.quantity_sold)[:10]
    no_sales = [i for i in items if i.quantity_sold == 0]
    low_stock = [i for i in items if 0 < i.current_stock <= i.min_stock_threshold]

    cat_rows = (
        await db.execute(
            select(
                Category.id,
                func.coalesce(Category.name, "Uncategorized"),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.line_total), Decimal("0.00")),
            )
            .join(Sale, SaleItem.sale_id == Sale.id)
            .join(Product, SaleItem.product_id == Product.id)
            .outerjoin(Category, Product.category_id == Category.id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(Category.id, Category.name)
            .order_by(func.sum(SaleItem.line_total).desc())
        )
    ).all()
    category_perf = [
        SalesByCategoryItem(
            category_id=r[0],
            category_name=r[1],
            quantity_sold=int(r[2]),
            revenue=_money(r[3]),
        )
        for r in cat_rows
    ]

    return ProductReportResponse(
        period=meta,
        best_selling=best_selling,
        slow_moving=slow_moving,
        no_sales_in_period=no_sales,
        low_stock=low_stock,
        category_performance=category_perf,
    )


async def get_customer_report(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
) -> CustomerReportResponse:
    period, meta, _ = await _resolve_period(
        db, business_id, preset=preset, start_date=start_date, end_date=end_date
    )

    total_active = int(
        (
            await db.execute(
                select(func.count(Customer.id)).where(
                    Customer.business_id == business_id,
                    Customer.status == "active",
                )
            )
        ).scalar_one()
    )
    new_cust = int(
        (
            await db.execute(
                select(func.count(Customer.id)).where(
                    Customer.business_id == business_id,
                    Customer.is_walk_in.is_(False),
                    Customer.created_at >= period.start_utc,
                    Customer.created_at <= period.end_utc,
                )
            )
        ).scalar_one()
    )

    ret_subq = (
        select(Sale.customer_id)
        .where(
            Sale.business_id == business_id,
            Sale.customer_id.is_not(None),
            Sale.status.in_(_COMPLETED_SALE_STATUSES),
            Sale.completed_at <= period.end_utc,
        )
        .group_by(Sale.customer_id)
        .having(func.count(Sale.id) >= 2)
        .subquery()
    )
    returning_cust = int(
        (
            await db.execute(
                select(func.count(func.distinct(Sale.customer_id)))
                .join(Customer, Sale.customer_id == Customer.id)
                .where(
                    Sale.business_id == business_id,
                    Customer.is_walk_in.is_(False),
                    Sale.status.in_(_COMPLETED_SALE_STATUSES),
                    Sale.completed_at >= period.start_utc,
                    Sale.completed_at <= period.end_utc,
                    Sale.customer_id.in_(select(ret_subq.c.customer_id)),
                )
            )
        ).scalar_one()
    )

    cust_rows = (
        await db.execute(
            select(
                Sale.customer_id,
                func.coalesce(Customer.name, "Walk-in Customer"),
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                Sale.grand_total > Sale.amount_paid,
                                Sale.grand_total - Sale.amount_paid,
                            ),
                            else_=Decimal("0.00"),
                        )
                    ),
                    Decimal("0.00"),
                ),
            )
            .outerjoin(Customer, Sale.customer_id == Customer.id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= period.start_utc,
                Sale.completed_at <= period.end_utc,
            )
            .group_by(Sale.customer_id, Customer.name)
            .order_by(func.sum(Sale.grand_total).desc())
            .limit(20)
        )
    ).all()

    top_customers = []
    for r in cust_rows:
        orders = int(r[2])
        gross = _money(r[3])
        aov = _money(gross / Decimal(orders)) if orders > 0 else Decimal("0.00")
        top_customers.append(
            CustomerAnalyticsItem(
                customer_id=r[0],
                customer_name=r[1],
                orders_count=orders,
                gross_sales=gross,
                average_order_value=aov,
                outstanding_balance=_money(r[4]),
            )
        )

    return CustomerReportResponse(
        period=meta,
        total_active_customers=total_active,
        new_customers=new_cust,
        returning_customers=returning_cust,
        top_customers=top_customers,
    )
