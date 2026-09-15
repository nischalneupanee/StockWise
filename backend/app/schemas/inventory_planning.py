import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class InventoryHealthStatus(StrEnum):
    OUT_OF_STOCK = "OUT_OF_STOCK"
    CRITICAL = "CRITICAL"
    REORDER_REQUIRED = "REORDER_REQUIRED"
    HEALTHY = "HEALTHY"
    OVERSTOCKED = "OVERSTOCKED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class AbcClass(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class SlowMovingClass(StrEnum):
    NON_MOVING = "NON_MOVING"
    SLOW_MOVING = "SLOW_MOVING"


class PlanningSettingsResponse(BaseModel):
    default_lead_time_days: int
    review_period_days: int
    safety_stock_days: int
    slow_moving_days: int
    timezone: str
    currency_code: str
    currency_symbol: str


class PlanningSettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_lead_time_days: int | None = Field(default=None, ge=0, le=365)
    review_period_days: int | None = Field(default=None, ge=1, le=365)
    safety_stock_days: int | None = Field(default=None, ge=0, le=180)
    slow_moving_days: int | None = Field(default=None, ge=1, le=365)


class ProductPlanningConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_supplier_id: uuid.UUID | None = None
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    safety_stock: int | None = Field(default=None, ge=0, le=1_000_000)


class HealthBucketCount(BaseModel):
    status: InventoryHealthStatus
    count: int


class AbcBucketSummary(BaseModel):
    abc_class: AbcClass
    product_count: int
    net_sales_value: Decimal
    share_pct: Decimal


class InventoryPlanningOverviewResponse(BaseModel):
    period_days: int
    start_date: date
    end_date: date
    total_products_analyzed: int
    products_requiring_replenishment: int
    critical_stockout_risk_count: int
    out_of_stock_count: int
    overstocked_count: int
    slow_moving_count: int
    insufficient_data_count: int
    health_distribution: list[HealthBucketCount]
    abc_distribution: list[AbcBucketSummary]
    settings: PlanningSettingsResponse


class ReplenishmentRecommendationItem(BaseModel):
    product_id: uuid.UUID
    name: str
    sku: str
    unit: str
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = None
    current_stock: int
    min_stock_threshold: int
    units_sold: int
    avg_daily_demand: Decimal
    days_with_sales: int
    last_sale_date: date | None = None
    recent_trend_pct: Decimal | None = None
    lead_time_days: int
    lead_time_source: str
    safety_stock: int
    safety_stock_source: str
    reorder_point: int
    target_stock: int
    suggested_quantity: int
    estimated_days_remaining: Decimal | None = None
    health_status: InventoryHealthStatus
    abc_class: AbcClass
    stockout_risk_reason: str
    unit_cost: Decimal


class ProductPlanningExplanationResponse(BaseModel):
    item: ReplenishmentRecommendationItem
    period_days: int
    review_period_days: int
    demand_stddev: Decimal | None = None
    formula_reorder_point: str
    formula_target_stock: str
    formula_suggested_qty: str
    assumptions: list[str]


class DemandTrendPoint(BaseModel):
    bucket_date: date
    units_sold: int
    net_sales_value: Decimal


class DemandAnalysisResponse(BaseModel):
    period_days: int
    start_date: date
    end_date: date
    total_units_sold: int
    total_net_sales_value: Decimal
    daily_trend: list[DemandTrendPoint]
    top_products: list[ReplenishmentRecommendationItem]


class AbcAnalysisItem(BaseModel):
    product_id: uuid.UUID
    name: str
    sku: str
    category_name: str | None = None
    current_stock: int
    net_units_sold: int
    net_sales_value: Decimal
    contribution_pct: Decimal
    cumulative_pct: Decimal
    abc_class: AbcClass


class AbcAnalysisResponse(BaseModel):
    period_days: int
    total_net_sales_value: Decimal
    a_threshold_pct: Decimal = Decimal("80.00")
    b_threshold_pct: Decimal = Decimal("95.00")
    items: list[AbcAnalysisItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class SlowMovingItem(BaseModel):
    product_id: uuid.UUID
    name: str
    sku: str
    category_name: str | None = None
    supplier_name: str | None = None
    current_stock: int
    unit_cost: Decimal
    stock_value: Decimal
    units_sold_in_period: int
    last_sale_date: date | None = None
    days_since_last_sale: int | None = None
    classification: SlowMovingClass


class SlowMovingResponse(BaseModel):
    period_days: int
    slow_moving_days_threshold: int
    total_slow_moving_stock_value: Decimal
    items: list[SlowMovingItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class DraftPurchaseFromPlanningItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(..., gt=0, le=1_000_000)
    supplier_id: uuid.UUID | None = None


class DraftPurchaseFromPlanningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: str | None = Field(default=None, max_length=2000)
    items: list[DraftPurchaseFromPlanningItem] = Field(..., min_length=1)


class CreatedDraftPurchaseSummary(BaseModel):
    purchase_id: uuid.UUID
    purchase_number: str
    supplier_id: uuid.UUID
    supplier_name: str | None = None
    item_count: int
    grand_total: Decimal


class DraftPurchaseFromPlanningResponse(BaseModel):
    created_purchases: list[CreatedDraftPurchaseSummary]
