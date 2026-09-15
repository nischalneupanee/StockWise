import math
import statistics
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError, StockWiseError
from app.models.business import BusinessSetting
from app.models.product import Product
from app.models.purchase import Purchase, PurchaseItem, PurchaseStatus
from app.models.sale import ReturnItem, Sale, SaleItem, SaleReturn, SaleStatus
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse
from app.schemas.inventory_planning import (
    AbcAnalysisItem,
    AbcAnalysisResponse,
    AbcBucketSummary,
    AbcClass,
    CreatedDraftPurchaseSummary,
    DemandAnalysisResponse,
    DemandTrendPoint,
    DraftPurchaseFromPlanningRequest,
    DraftPurchaseFromPlanningResponse,
    HealthBucketCount,
    InventoryHealthStatus,
    InventoryPlanningOverviewResponse,
    PlanningSettingsResponse,
    PlanningSettingsUpdateRequest,
    ProductPlanningConfigUpdateRequest,
    ProductPlanningExplanationResponse,
    ReplenishmentRecommendationItem,
    SlowMovingClass,
    SlowMovingItem,
    SlowMovingResponse,
)
from app.schemas.purchase import PurchaseCreateRequest, PurchaseItemCreateRequest
from app.services import purchase_service
from app.services.audit_service import record_audit_event

_COMPLETED_SALE_STATUSES = (
    str(SaleStatus.COMPLETED),
    str(SaleStatus.PARTIALLY_RETURNED),
    str(SaleStatus.RETURNED),
)
_SUPPORTED_PERIODS = (30, 60, 90, 180)


def _q2(val: Decimal | int | float) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _get_business_settings_row(db: AsyncSession, business_id: uuid.UUID) -> BusinessSetting:
    row = (
        await db.execute(select(BusinessSetting).where(BusinessSetting.business_id == business_id))
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(message="Business settings not found.", code="SETTINGS_NOT_FOUND")
    return row


def _to_planning_settings_response(row: BusinessSetting) -> PlanningSettingsResponse:
    return PlanningSettingsResponse(
        default_lead_time_days=row.default_lead_time_days,
        review_period_days=row.review_period_days,
        safety_stock_days=row.safety_stock_days,
        slow_moving_days=row.slow_moving_days,
        timezone=row.timezone,
        currency_code=row.currency_code,
        currency_symbol=row.currency_symbol,
    )


async def get_planning_settings(
    db: AsyncSession, business_id: uuid.UUID
) -> PlanningSettingsResponse:
    row = await _get_business_settings_row(db, business_id)
    return _to_planning_settings_response(row)


async def update_planning_settings(
    db: AsyncSession,
    actor: User,
    payload: PlanningSettingsUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> PlanningSettingsResponse:
    row = await _get_business_settings_row(db, actor.business_id)
    updated: list[str] = []
    for field in (
        "default_lead_time_days",
        "review_period_days",
        "safety_stock_days",
        "slow_moving_days",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(row, field, val)
            updated.append(field)

    await record_audit_event(
        db,
        event_type="INVENTORY_PLANNING_SETTINGS_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="business_settings",
        entity_id=row.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"updated_fields": updated},
    )
    await db.commit()
    await db.refresh(row)
    return _to_planning_settings_response(row)


async def update_product_planning_config(
    db: AsyncSession,
    actor: User,
    product_id: uuid.UUID,
    payload: ProductPlanningConfigUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> dict[str, object]:
    product = (
        await db.execute(
            select(Product).where(
                Product.id == product_id,
                Product.business_id == actor.business_id,
            )
        )
    ).scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found.", code="PRODUCT_NOT_FOUND")

    if payload.preferred_supplier_id is not None:
        sup = (
            await db.execute(
                select(Supplier).where(
                    Supplier.id == payload.preferred_supplier_id,
                    Supplier.business_id == actor.business_id,
                )
            )
        ).scalar_one_or_none()
        if sup is None:
            raise NotFoundError(message="Supplier not found.", code="SUPPLIER_NOT_FOUND")
        product.preferred_supplier_id = sup.id
    elif "preferred_supplier_id" in payload.model_fields_set:
        product.preferred_supplier_id = None

    if "lead_time_days" in payload.model_fields_set:
        product.lead_time_days = payload.lead_time_days
    if "safety_stock" in payload.model_fields_set:
        product.safety_stock = payload.safety_stock

    await record_audit_event(
        db,
        event_type="PRODUCT_PLANNING_CONFIG_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="product",
        entity_id=product.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata=payload.model_dump(mode="json"),
    )
    await db.commit()
    return {
        "product_id": product.id,
        "preferred_supplier_id": product.preferred_supplier_id,
        "lead_time_days": product.lead_time_days,
        "safety_stock": product.safety_stock,
    }


def _validate_period_days(period_days: int) -> int:
    if period_days not in _SUPPORTED_PERIODS:
        raise StockWiseError(
            message=f"period_days must be one of {_SUPPORTED_PERIODS}.",
            code="INVALID_PERIOD",
            status_code=400,
        )
    return period_days


async def _compute_all_product_metrics(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
) -> tuple[
    BusinessSetting,
    date,
    date,
    list[ReplenishmentRecommendationItem],
    list[AbcAnalysisItem],
    list[SlowMovingItem],
    list[DemandTrendPoint],
    dict[uuid.UUID, Decimal | None],
]:
    """Compute unified demand, replenishment, ABC, and slow-moving metrics in batch queries."""
    _validate_period_days(period_days)
    settings_row = await _get_business_settings_row(db, business_id)
    tz = ZoneInfo(settings_row.timezone)
    today_local = datetime.now(UTC).astimezone(tz).date()
    start_date = today_local - timedelta(days=period_days - 1)
    end_date = today_local
    midpoint_date = start_date + timedelta(days=period_days // 2)

    start_dt_utc = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)
    end_dt_utc = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)

    # 1. Active products + categories
    products = list(
        (
            await db.execute(
                select(Product)
                .options(selectinload(Product.category))
                .where(
                    Product.business_id == business_id,
                    Product.status == str(EntityStatus.ACTIVE),
                )
                .order_by(Product.name.asc())
            )
        )
        .scalars()
        .all()
    )

    # 2. Suppliers map
    suppliers_by_id = {
        s.id: s
        for s in (await db.execute(select(Supplier).where(Supplier.business_id == business_id)))
        .scalars()
        .all()
    }

    # 3. Latest purchase supplier per product (fallback when preferred_supplier_id is None)
    po_sup_rows = (
        await db.execute(
            select(PurchaseItem.product_id, Purchase.supplier_id)
            .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
            .where(
                Purchase.business_id == business_id,
                Purchase.status != str(PurchaseStatus.CANCELLED),
            )
            .order_by(Purchase.order_date.desc(), Purchase.created_at.desc())
        )
    ).all()
    latest_supplier_by_product: dict[uuid.UUID, uuid.UUID] = {}
    for prod_id, sup_id in po_sup_rows:
        if prod_id not in latest_supplier_by_product:
            latest_supplier_by_product[prod_id] = sup_id

    # 4. Daily completed sales per product in period (local business date)
    local_sale_date = func.date(func.timezone(settings_row.timezone, Sale.completed_at))
    sale_rows = (
        await db.execute(
            select(
                SaleItem.product_id,
                local_sale_date.label("sale_date"),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.line_total), Decimal("0.00")),
            )
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                Sale.completed_at >= start_dt_utc,
                Sale.completed_at < end_dt_utc,
            )
            .group_by(SaleItem.product_id, local_sale_date)
        )
    ).all()

    # 5. Daily accepted returns per product in period (local business date)
    local_ret_date = func.date(func.timezone(settings_row.timezone, SaleReturn.processed_at))
    ret_rows = (
        await db.execute(
            select(
                ReturnItem.product_id,
                local_ret_date.label("ret_date"),
                func.coalesce(func.sum(ReturnItem.quantity_returned), 0),
                func.coalesce(func.sum(ReturnItem.refund_amount), Decimal("0.00")),
            )
            .join(SaleReturn, SaleReturn.id == ReturnItem.return_id)
            .join(Sale, Sale.id == SaleReturn.sale_id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
                SaleReturn.status == "ACCEPTED",
                SaleReturn.processed_at >= start_dt_utc,
                SaleReturn.processed_at < end_dt_utc,
            )
            .group_by(ReturnItem.product_id, local_ret_date)
        )
    ).all()

    # 6. All-time last sale date per product
    last_sale_rows = (
        await db.execute(
            select(
                SaleItem.product_id,
                func.max(func.date(func.timezone(settings_row.timezone, Sale.completed_at))),
            )
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.business_id == business_id,
                Sale.status.in_(_COMPLETED_SALE_STATUSES),
            )
            .group_by(SaleItem.product_id)
        )
    ).all()
    all_time_last_sale: dict[uuid.UUID, date | None] = {r[0]: r[1] for r in last_sale_rows}

    # Build per-product & overall daily net series
    prod_daily_units: dict[uuid.UUID, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    prod_gross_units: dict[uuid.UUID, int] = defaultdict(int)
    prod_gross_val: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0.00"))
    prod_ret_units: dict[uuid.UUID, int] = defaultdict(int)
    prod_ret_val: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0.00"))
    prod_days_with_sales: dict[uuid.UUID, set[date]] = defaultdict(set)
    overall_daily_units: dict[date, int] = defaultdict(int)
    overall_daily_val: dict[date, Decimal] = defaultdict(lambda: Decimal("0.00"))

    for prod_id, s_date, qty, val in sale_rows:
        q_int = int(qty)
        v_dec = _q2(val)
        prod_gross_units[prod_id] += q_int
        prod_gross_val[prod_id] += v_dec
        prod_daily_units[prod_id][s_date] += q_int
        if q_int > 0:
            prod_days_with_sales[prod_id].add(s_date)
        overall_daily_units[s_date] += q_int
        overall_daily_val[s_date] += v_dec

    for prod_id, r_date, qty, val in ret_rows:
        q_int = int(qty)
        v_dec = _q2(val)
        prod_ret_units[prod_id] += q_int
        prod_ret_val[prod_id] += v_dec
        prod_daily_units[prod_id][r_date] -= q_int
        overall_daily_units[r_date] -= q_int
        overall_daily_val[r_date] -= v_dec

    # Build full daily trend series
    daily_trend: list[DemandTrendPoint] = []
    cur = start_date
    while cur <= end_date:
        daily_trend.append(
            DemandTrendPoint(
                bucket_date=cur,
                units_sold=max(0, overall_daily_units.get(cur, 0)),
                net_sales_value=max(
                    Decimal("0.00"),
                    _q2(overall_daily_val.get(cur, Decimal("0.00"))),
                ),
            )
        )
        cur += timedelta(days=1)

    # First pass: compute net sales contribution for ABC classification
    abc_raw: list[tuple[Product, int, Decimal]] = []
    total_net_sales_value = Decimal("0.00")
    for p in products:
        net_u = max(0, prod_gross_units[p.id] - prod_ret_units[p.id])
        net_v = max(Decimal("0.00"), _q2(prod_gross_val[p.id] - prod_ret_val[p.id]))
        total_net_sales_value += net_v
        abc_raw.append((p, net_u, net_v))

    abc_raw.sort(key=lambda x: (-x[2], -x[1], x[0].sku, str(x[0].id)))
    abc_items: list[AbcAnalysisItem] = []
    abc_class_by_product: dict[uuid.UUID, AbcClass] = {}
    cum_pct = Decimal("0.00")

    for p, net_u, net_v in abc_raw:
        if total_net_sales_value > Decimal("0.00") and net_v > Decimal("0.00"):
            prev_cum_pct = cum_pct
            contrib_pct = _q2((net_v / total_net_sales_value) * Decimal("100"))
            cum_pct = min(Decimal("100.00"), _q2(cum_pct + contrib_pct))
            if prev_cum_pct < Decimal("80.00"):
                cls = AbcClass.A
            elif prev_cum_pct < Decimal("95.00"):
                cls = AbcClass.B
            else:
                cls = AbcClass.C
        else:
            contrib_pct = Decimal("0.00")
            cls = AbcClass.C
            if total_net_sales_value > Decimal("0.00"):
                cum_pct = Decimal("100.00") if cum_pct > Decimal("0.00") else Decimal("0.00")

        abc_class_by_product[p.id] = cls
        abc_items.append(
            AbcAnalysisItem(
                product_id=p.id,
                name=p.name,
                sku=p.sku,
                category_name=p.category.name if p.category else None,
                current_stock=p.current_stock,
                net_units_sold=net_u,
                net_sales_value=net_v,
                contribution_pct=contrib_pct,
                cumulative_pct=cum_pct,
                abc_class=cls,
            )
        )

    # Second pass: replenishment, health classification, and slow-moving
    recommendations: list[ReplenishmentRecommendationItem] = []
    slow_moving: list[SlowMovingItem] = []
    stddev_by_product: dict[uuid.UUID, Decimal | None] = {}

    for p in products:
        net_u = max(0, prod_gross_units[p.id] - prod_ret_units[p.id])
        days_with_sales = len(prod_days_with_sales[p.id])
        avg_daily = _q2(Decimal(net_u) / Decimal(period_days))
        last_sale = all_time_last_sale.get(p.id)

        # Recent trend: second half vs first half of period
        first_half = sum(max(0, q) for d, q in prod_daily_units[p.id].items() if d < midpoint_date)
        second_half = sum(
            max(0, q) for d, q in prod_daily_units[p.id].items() if d >= midpoint_date
        )
        if first_half > 0:
            trend_pct: Decimal | None = _q2(
                ((Decimal(second_half) - Decimal(first_half)) / Decimal(first_half))
                * Decimal("100")
            )
        else:
            trend_pct = None

        # Daily standard deviation across full period when >= 5 days have sales
        daily_stddev_dec: Decimal | None = None
        if days_with_sales >= 5:
            series = [
                max(0, prod_daily_units[p.id].get(start_date + timedelta(days=i), 0))
                for i in range(period_days)
            ]
            sd = statistics.pstdev(series)
            daily_stddev_dec = _q2(sd)
        stddev_by_product[p.id] = daily_stddev_dec

        # Supplier & lead time resolution
        resolved_sup_id = p.preferred_supplier_id or latest_supplier_by_product.get(p.id)
        resolved_sup = suppliers_by_id.get(resolved_sup_id) if resolved_sup_id else None
        if p.lead_time_days is not None:
            lead_time = p.lead_time_days
            lead_source = "Product override"
        elif resolved_sup is not None and resolved_sup.lead_time_days is not None:
            lead_time = resolved_sup.lead_time_days
            lead_source = f"Supplier ({resolved_sup.name})"
        else:
            lead_time = settings_row.default_lead_time_days
            lead_source = "Business default"

        # Safety stock resolution
        if p.safety_stock is not None:
            safety_stock = p.safety_stock
            safety_source = "Product override"
        elif daily_stddev_dec is not None and daily_stddev_dec > Decimal("0.00"):
            safety_stock = math.ceil(1.65 * float(daily_stddev_dec) * math.sqrt(max(1, lead_time)))
            safety_source = "Demand variability (95% service factor)"
        else:
            safety_stock = math.ceil(float(avg_daily) * settings_row.safety_stock_days)
            safety_source = f"Business safety policy ({settings_row.safety_stock_days}d)"

        reorder_point = math.ceil(float(avg_daily) * lead_time) + safety_stock
        target_stock = (
            math.ceil(float(avg_daily) * (lead_time + settings_row.review_period_days))
            + safety_stock
        )
        if p.current_stock == 0 and target_stock == 0 and p.min_stock_threshold > 0:
            suggested_qty = p.min_stock_threshold
        else:
            suggested_qty = max(0, target_stock - p.current_stock)

        est_days_rem: Decimal | None = (
            _q2(Decimal(p.current_stock) / avg_daily) if avg_daily > Decimal("0.00") else None
        )

        # Health status precedence
        if p.current_stock == 0:
            health = InventoryHealthStatus.OUT_OF_STOCK
            risk_reason = "Zero units currently on hand."
        elif days_with_sales < 3:
            health = InventoryHealthStatus.INSUFFICIENT_DATA
            risk_reason = (
                f"Only {days_with_sales} sale day(s) in last {period_days} days; "
                "need >= 3 for reliable demand forecast."
            )
        elif (est_days_rem is not None and est_days_rem < Decimal(lead_time)) or (
            safety_stock > 0 and p.current_stock <= safety_stock
        ):
            health = InventoryHealthStatus.CRITICAL
            risk_reason = (
                f"Estimated {est_days_rem}d remaining vs {lead_time}d lead time "
                f"(safety stock: {safety_stock})."
            )
        elif p.current_stock <= reorder_point or p.current_stock <= p.min_stock_threshold:
            health = InventoryHealthStatus.REORDER_REQUIRED
            risk_reason = (
                f"Stock ({p.current_stock}) is at or below reorder point ({reorder_point})."
            )
        elif est_days_rem is not None and est_days_rem > Decimal(
            (lead_time + settings_row.review_period_days) * 2
        ):
            health = InventoryHealthStatus.OVERSTOCKED
            risk_reason = (
                f"Estimated {est_days_rem}d cover exceeds 2x lead+review window "
                f"({(lead_time + settings_row.review_period_days) * 2}d)."
            )
        else:
            health = InventoryHealthStatus.HEALTHY
            risk_reason = "Stock covers lead time and review period comfortably."

        recommendations.append(
            ReplenishmentRecommendationItem(
                product_id=p.id,
                name=p.name,
                sku=p.sku,
                unit=p.unit,
                category_id=p.category_id,
                category_name=p.category.name if p.category else None,
                supplier_id=resolved_sup.id if resolved_sup else None,
                supplier_name=resolved_sup.name if resolved_sup else None,
                current_stock=p.current_stock,
                min_stock_threshold=p.min_stock_threshold,
                units_sold=net_u,
                avg_daily_demand=avg_daily,
                days_with_sales=days_with_sales,
                last_sale_date=last_sale,
                recent_trend_pct=trend_pct,
                lead_time_days=lead_time,
                lead_time_source=lead_source,
                safety_stock=safety_stock,
                safety_stock_source=safety_source,
                reorder_point=reorder_point,
                target_stock=target_stock,
                suggested_quantity=suggested_qty,
                estimated_days_remaining=est_days_rem,
                health_status=health,
                abc_class=abc_class_by_product[p.id],
                stockout_risk_reason=risk_reason,
                unit_cost=p.purchase_price,
            )
        )

        # Slow-moving / non-moving check
        if p.current_stock > 0:
            days_since = (today_local - last_sale).days if last_sale is not None else None
            slow_cls: SlowMovingClass | None = None
            if last_sale is None:
                slow_cls = SlowMovingClass.NON_MOVING
            elif days_since is not None and days_since >= settings_row.slow_moving_days:
                slow_cls = SlowMovingClass.SLOW_MOVING

            if slow_cls is not None:
                slow_moving.append(
                    SlowMovingItem(
                        product_id=p.id,
                        name=p.name,
                        sku=p.sku,
                        category_name=p.category.name if p.category else None,
                        supplier_name=resolved_sup.name if resolved_sup else None,
                        current_stock=p.current_stock,
                        unit_cost=p.purchase_price,
                        stock_value=_q2(Decimal(p.current_stock) * p.purchase_price),
                        units_sold_in_period=net_u,
                        last_sale_date=last_sale,
                        days_since_last_sale=days_since,
                        classification=slow_cls,
                    )
                )

    return (
        settings_row,
        start_date,
        end_date,
        recommendations,
        abc_items,
        slow_moving,
        daily_trend,
        stddev_by_product,
    )


def _filter_recommendations(
    items: list[ReplenishmentRecommendationItem],
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    health_status: InventoryHealthStatus | None = None,
    abc_class: AbcClass | None = None,
) -> list[ReplenishmentRecommendationItem]:
    res = items
    if search and search.strip():
        q = search.strip().lower()
        res = [r for r in res if q in r.name.lower() or q in r.sku.lower()]
    if category_id is not None:
        res = [r for r in res if r.category_id == category_id]
    if supplier_id is not None:
        res = [r for r in res if r.supplier_id == supplier_id]
    if health_status is not None:
        res = [r for r in res if r.health_status == health_status]
    if abc_class is not None:
        res = [r for r in res if r.abc_class == abc_class]
    return res


async def get_overview(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
) -> InventoryPlanningOverviewResponse:
    (
        settings_row,
        start_date,
        end_date,
        recs,
        abc_items,
        slow_items,
        _,
        _,
    ) = await _compute_all_product_metrics(db, business_id, period_days=period_days)

    health_counts: dict[InventoryHealthStatus, int] = {s: 0 for s in InventoryHealthStatus}
    for r in recs:
        health_counts[r.health_status] += 1

    abc_counts: dict[AbcClass, int] = {c: 0 for c in AbcClass}
    abc_sales: dict[AbcClass, Decimal] = {c: Decimal("0.00") for c in AbcClass}
    total_sales = Decimal("0.00")
    for a in abc_items:
        abc_counts[a.abc_class] += 1
        abc_sales[a.abc_class] += a.net_sales_value
        total_sales += a.net_sales_value

    abc_dist = [
        AbcBucketSummary(
            abc_class=c,
            product_count=abc_counts[c],
            net_sales_value=_q2(abc_sales[c]),
            share_pct=_q2((abc_sales[c] / total_sales) * Decimal("100"))
            if total_sales > Decimal("0.00")
            else Decimal("0.00"),
        )
        for c in AbcClass
    ]

    return InventoryPlanningOverviewResponse(
        period_days=period_days,
        start_date=start_date,
        end_date=end_date,
        total_products_analyzed=len(recs),
        products_requiring_replenishment=sum(
            1
            for r in recs
            if r.health_status
            in {
                InventoryHealthStatus.OUT_OF_STOCK,
                InventoryHealthStatus.CRITICAL,
                InventoryHealthStatus.REORDER_REQUIRED,
            }
        ),
        critical_stockout_risk_count=health_counts[InventoryHealthStatus.CRITICAL],
        out_of_stock_count=health_counts[InventoryHealthStatus.OUT_OF_STOCK],
        overstocked_count=health_counts[InventoryHealthStatus.OVERSTOCKED],
        slow_moving_count=len(slow_items),
        insufficient_data_count=health_counts[InventoryHealthStatus.INSUFFICIENT_DATA],
        health_distribution=[
            HealthBucketCount(status=s, count=health_counts[s]) for s in InventoryHealthStatus
        ],
        abc_distribution=abc_dist,
        settings=_to_planning_settings_response(settings_row),
    )


async def list_recommendations(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    health_status: InventoryHealthStatus | None = None,
    abc_class: AbcClass | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[ReplenishmentRecommendationItem]:
    _, _, _, recs, _, _, _, _ = await _compute_all_product_metrics(
        db, business_id, period_days=period_days
    )
    filtered = _filter_recommendations(
        recs,
        search=search,
        category_id=category_id,
        supplier_id=supplier_id,
        health_status=health_status,
        abc_class=abc_class,
    )
    priority = {
        InventoryHealthStatus.OUT_OF_STOCK: 0,
        InventoryHealthStatus.CRITICAL: 1,
        InventoryHealthStatus.REORDER_REQUIRED: 2,
        InventoryHealthStatus.INSUFFICIENT_DATA: 3,
        InventoryHealthStatus.HEALTHY: 4,
        InventoryHealthStatus.OVERSTOCKED: 5,
    }
    filtered.sort(key=lambda r: (priority[r.health_status], -r.suggested_quantity, r.name))
    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    return PaginatedResponse[ReplenishmentRecommendationItem](
        items=filtered[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_demand_analysis(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
) -> DemandAnalysisResponse:
    _, start_date, end_date, recs, _, _, daily_trend, _ = await _compute_all_product_metrics(
        db, business_id, period_days=period_days
    )
    top = sorted(recs, key=lambda r: (-r.units_sold, r.name))[:10]
    total_units = sum(p.units_sold for p in daily_trend)
    total_val = _q2(sum((p.net_sales_value for p in daily_trend), Decimal("0.00")))
    return DemandAnalysisResponse(
        period_days=period_days,
        start_date=start_date,
        end_date=end_date,
        total_units_sold=total_units,
        total_net_sales_value=total_val,
        daily_trend=daily_trend,
        top_products=top,
    )


async def get_abc_analysis(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
    abc_class: AbcClass | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AbcAnalysisResponse:
    _, _, _, _, abc_items, _, _, _ = await _compute_all_product_metrics(
        db, business_id, period_days=period_days
    )
    total_val = _q2(sum((a.net_sales_value for a in abc_items), Decimal("0.00")))
    filtered = abc_items
    if abc_class is not None:
        filtered = [a for a in filtered if a.abc_class == abc_class]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [a for a in filtered if q in a.name.lower() or q in a.sku.lower()]

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    return AbcAnalysisResponse(
        period_days=period_days,
        total_net_sales_value=total_val,
        items=filtered[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_slow_moving(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    period_days: int = 30,
    classification: SlowMovingClass | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> SlowMovingResponse:
    settings_row, _, _, _, _, slow_items, _, _ = await _compute_all_product_metrics(
        db, business_id, period_days=period_days
    )
    filtered = slow_items
    if classification is not None:
        filtered = [s for s in filtered if s.classification == classification]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [s for s in filtered if q in s.name.lower() or q in s.sku.lower()]

    filtered.sort(key=lambda s: (-s.stock_value, s.name))
    total_val = _q2(sum((s.stock_value for s in filtered), Decimal("0.00")))
    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    return SlowMovingResponse(
        period_days=period_days,
        slow_moving_days_threshold=settings_row.slow_moving_days,
        total_slow_moving_stock_value=total_val,
        items=filtered[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_product_explanation(
    db: AsyncSession,
    business_id: uuid.UUID,
    product_id: uuid.UUID,
    *,
    period_days: int = 30,
) -> ProductPlanningExplanationResponse:
    settings_row, _, _, recs, _, _, _, stddev_map = await _compute_all_product_metrics(
        db, business_id, period_days=period_days
    )
    item = next((r for r in recs if r.product_id == product_id), None)
    if item is None:
        raise NotFoundError(message="Product not found.", code="PRODUCT_NOT_FOUND")

    return ProductPlanningExplanationResponse(
        item=item,
        period_days=period_days,
        review_period_days=settings_row.review_period_days,
        demand_stddev=stddev_map.get(product_id),
        formula_reorder_point=(
            f"ceil({item.avg_daily_demand} * {item.lead_time_days}d) + {item.safety_stock} "
            f"= {item.reorder_point}"
        ),
        formula_target_stock=(
            f"ceil({item.avg_daily_demand} * ({item.lead_time_days}d + "
            f"{settings_row.review_period_days}d)) + {item.safety_stock} = {item.target_stock}"
        ),
        formula_suggested_qty=(
            f"max(0, {item.target_stock} - {item.current_stock}) = {item.suggested_quantity}"
        ),
        assumptions=[
            f"Historical demand window: {period_days} days ({settings_row.timezone}).",
            f"Lead time: {item.lead_time_days} days ({item.lead_time_source}).",
            f"Safety stock: {item.safety_stock} units ({item.safety_stock_source}).",
            f"Review period: {settings_row.review_period_days} days.",
            (
                "Observed historical demand is used as an operational guide, "
                "not a guaranteed forecast."
            ),
        ],
    )


async def create_draft_purchases_from_planning(
    db: AsyncSession,
    actor: User,
    payload: DraftPurchaseFromPlanningRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> DraftPurchaseFromPlanningResponse:
    settings_row, _, end_date, recs, _, _, _, _ = await _compute_all_product_metrics(
        db, actor.business_id, period_days=30
    )
    recs_by_product = {r.product_id: r for r in recs}

    grouped: dict[uuid.UUID, list[PurchaseItemCreateRequest]] = defaultdict(list)
    for item in payload.items:
        rec = recs_by_product.get(item.product_id)
        if rec is None:
            raise NotFoundError(
                message=f"Active product '{item.product_id}' not found.",
                code="PRODUCT_NOT_FOUND",
            )
        sup_id = item.supplier_id or rec.supplier_id
        if sup_id is None:
            raise StockWiseError(
                message=f"Product '{rec.sku}' has no assigned supplier. Please select one.",
                code="SUPPLIER_REQUIRED",
                status_code=400,
            )
        grouped[sup_id].append(
            PurchaseItemCreateRequest(
                product_id=item.product_id,
                ordered_quantity=item.quantity,
                unit_cost=rec.unit_cost,
            )
        )

    created: list[CreatedDraftPurchaseSummary] = []
    for sup_id, po_items in grouped.items():
        po = await purchase_service.create_purchase(
            db,
            actor,
            PurchaseCreateRequest(
                supplier_id=sup_id,
                order_date=end_date,
                notes=payload.notes or "Draft created from Inventory Planning",
                items=po_items,
            ),
            request_id=request_id,
            ip_address=ip_address,
        )
        created.append(
            CreatedDraftPurchaseSummary(
                purchase_id=po.id,
                purchase_number=po.purchase_number,
                supplier_id=po.supplier_id,
                supplier_name=po.supplier_name,
                item_count=len(po.items),
                grand_total=po.grand_total,
            )
        )

    return DraftPurchaseFromPlanningResponse(created_purchases=created)
