import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.inventory_planning import (
    AbcAnalysisResponse,
    AbcClass,
    DemandAnalysisResponse,
    DraftPurchaseFromPlanningRequest,
    DraftPurchaseFromPlanningResponse,
    InventoryHealthStatus,
    InventoryPlanningOverviewResponse,
    PlanningSettingsResponse,
    PlanningSettingsUpdateRequest,
    ProductPlanningConfigUpdateRequest,
    ProductPlanningExplanationResponse,
    ReplenishmentRecommendationItem,
    SlowMovingClass,
    SlowMovingResponse,
)
from app.services import inventory_planning_service
from app.utils.exports import stream_csv_response

router = APIRouter(prefix="/inventory-planning", tags=["Inventory Planning"])


@router.get("/overview", response_model=InventoryPlanningOverviewResponse)
async def get_inventory_planning_overview(
    period_days: int = Query(default=30),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> InventoryPlanningOverviewResponse:
    return await inventory_planning_service.get_overview(
        db, current_user.business_id, period_days=period_days
    )


@router.get(
    "/recommendations",
    response_model=PaginatedResponse[ReplenishmentRecommendationItem],
)
async def list_replenishment_recommendations(
    period_days: int = Query(default=30),
    search: str | None = Query(default=None, max_length=120),
    category_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    health_status: InventoryHealthStatus | None = Query(default=None),
    abc_class: AbcClass | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ReplenishmentRecommendationItem]:
    return await inventory_planning_service.list_recommendations(
        db,
        current_user.business_id,
        period_days=period_days,
        search=search,
        category_id=category_id,
        supplier_id=supplier_id,
        health_status=health_status,
        abc_class=abc_class,
        page=page,
        page_size=page_size,
    )


@router.get("/demand-analysis", response_model=DemandAnalysisResponse)
async def get_demand_analysis(
    period_days: int = Query(default=30),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> DemandAnalysisResponse:
    return await inventory_planning_service.get_demand_analysis(
        db, current_user.business_id, period_days=period_days
    )


@router.get("/abc-analysis", response_model=AbcAnalysisResponse)
async def get_abc_analysis(
    period_days: int = Query(default=30),
    abc_class: AbcClass | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> AbcAnalysisResponse:
    return await inventory_planning_service.get_abc_analysis(
        db,
        current_user.business_id,
        period_days=period_days,
        abc_class=abc_class,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/slow-moving", response_model=SlowMovingResponse)
async def get_slow_moving_inventory(
    period_days: int = Query(default=30),
    classification: SlowMovingClass | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> SlowMovingResponse:
    return await inventory_planning_service.get_slow_moving(
        db,
        current_user.business_id,
        period_days=period_days,
        classification=classification,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/products/{product_id}/explanation",
    response_model=ProductPlanningExplanationResponse,
)
async def get_product_planning_explanation(
    product_id: uuid.UUID,
    period_days: int = Query(default=30),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> ProductPlanningExplanationResponse:
    return await inventory_planning_service.get_product_explanation(
        db, current_user.business_id, product_id, period_days=period_days
    )


@router.patch("/products/{product_id}/config")
async def update_product_planning_config(
    product_id: uuid.UUID,
    payload: ProductPlanningConfigUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    return await inventory_planning_service.update_product_planning_config(
        db,
        current_user,
        product_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/settings", response_model=PlanningSettingsResponse)
async def get_planning_settings(
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> PlanningSettingsResponse:
    return await inventory_planning_service.get_planning_settings(db, current_user.business_id)


@router.patch("/settings", response_model=PlanningSettingsResponse)
async def update_planning_settings(
    payload: PlanningSettingsUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> PlanningSettingsResponse:
    return await inventory_planning_service.update_planning_settings(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/draft-purchases",
    response_model=DraftPurchaseFromPlanningResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_draft_purchases_from_planning(
    payload: DraftPurchaseFromPlanningRequest,
    request: Request,
    _: User = Depends(require_permission(Permission.PURCHASES_CREATE)),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> DraftPurchaseFromPlanningResponse:
    return await inventory_planning_service.create_draft_purchases_from_planning(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/export")
async def export_inventory_planning(
    report: Literal["recommendations", "abc", "slow_moving"] = Query(default="recommendations"),
    period_days: int = Query(default=30),
    search: str | None = Query(default=None, max_length=120),
    category_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    health_status: InventoryHealthStatus | None = Query(default=None),
    abc_class: AbcClass | None = Query(default=None),
    classification: SlowMovingClass | None = Query(default=None),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.INVENTORY_PLANNING_READ)),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    if report == "abc":
        data = await inventory_planning_service.get_abc_analysis(
            db,
            current_user.business_id,
            period_days=period_days,
            abc_class=abc_class,
            search=search,
            page=1,
            page_size=10_000,
        )
        headers = [
            "SKU",
            "Product",
            "Category",
            "Current Stock",
            "Net Units Sold",
            "Net Sales Value",
            "Contribution %",
            "Cumulative %",
            "ABC Class",
        ]
        rows = [
            [
                i.sku,
                i.name,
                i.category_name or "",
                i.current_stock,
                i.net_units_sold,
                i.net_sales_value,
                i.contribution_pct,
                i.cumulative_pct,
                i.abc_class,
            ]
            for i in data.items
        ]
        return stream_csv_response(
            filename=f"inventory-abc-{period_days}d.csv",
            headers=headers,
            rows=rows,
        )

    if report == "slow_moving":
        data = await inventory_planning_service.get_slow_moving(
            db,
            current_user.business_id,
            period_days=period_days,
            classification=classification,
            search=search,
            page=1,
            page_size=10_000,
        )
        headers = [
            "SKU",
            "Product",
            "Category",
            "Supplier",
            "Current Stock",
            "Unit Cost",
            "Stock Value",
            "Units Sold in Period",
            "Last Sale Date",
            "Days Since Last Sale",
            "Classification",
        ]
        rows = [
            [
                i.sku,
                i.name,
                i.category_name or "",
                i.supplier_name or "",
                i.current_stock,
                i.unit_cost,
                i.stock_value,
                i.units_sold_in_period,
                i.last_sale_date.isoformat() if i.last_sale_date else "Never",
                i.days_since_last_sale if i.days_since_last_sale is not None else "N/A",
                i.classification,
            ]
            for i in data.items
        ]
        return stream_csv_response(
            filename=f"inventory-slow-moving-{period_days}d.csv",
            headers=headers,
            rows=rows,
        )

    data = await inventory_planning_service.list_recommendations(
        db,
        current_user.business_id,
        period_days=period_days,
        search=search,
        category_id=category_id,
        supplier_id=supplier_id,
        health_status=health_status,
        abc_class=abc_class,
        page=1,
        page_size=10_000,
    )
    headers = [
        "SKU",
        "Product",
        "Category",
        "Supplier",
        "Current Stock",
        "Avg Daily Demand",
        "Lead Time Days",
        "Safety Stock",
        "Reorder Point",
        "Target Stock",
        "Suggested Quantity",
        "Est. Days Remaining",
        "Health Status",
        "ABC Class",
        "Risk Reason",
    ]
    rows = [
        [
            i.sku,
            i.name,
            i.category_name or "",
            i.supplier_name or "",
            i.current_stock,
            i.avg_daily_demand,
            i.lead_time_days,
            i.safety_stock,
            i.reorder_point,
            i.target_stock,
            i.suggested_quantity,
            i.estimated_days_remaining if i.estimated_days_remaining is not None else "N/A",
            i.health_status,
            i.abc_class,
            i.stockout_risk_reason,
        ]
        for i in data.items
    ]
    return stream_csv_response(
        filename=f"inventory-replenishment-{period_days}d.csv",
        headers=headers,
        rows=rows,
    )
