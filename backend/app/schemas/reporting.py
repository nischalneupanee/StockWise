import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel

from app.schemas.inventory import InventorySummaryResponse


class ReportGroupBy(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class ExportFormat(StrEnum):
    CSV = "csv"
    PDF = "pdf"


class DateRangeMeta(BaseModel):
    preset: str
    start_date: date
    end_date: date
    timezone: str
    prev_start_date: date
    prev_end_date: date


class DashboardSalesKPIs(BaseModel):
    gross_sales: Decimal
    accepted_returns: Decimal
    net_sales: Decimal
    completed_sales_count: int
    average_order_value: Decimal
    prev_net_sales: Decimal
    net_sales_change_pct: Decimal | None = None


class DashboardPurchasingKPIs(BaseModel):
    total_purchases: int
    ordered_value: Decimal
    received_value: Decimal
    outstanding_value: Decimal
    partially_received_count: int


class DashboardCustomerKPIs(BaseModel):
    total_active_customers: int
    new_customers: int
    returning_customers: int


class DashboardFinancialKPIs(BaseModel):
    payments_collected: Decimal
    refunds_recorded: Decimal
    net_collected: Decimal
    outstanding_receivables: Decimal


class DashboardOverviewResponse(BaseModel):
    period: DateRangeMeta
    sales: DashboardSalesKPIs
    inventory: InventorySummaryResponse
    purchasing: DashboardPurchasingKPIs
    customers: DashboardCustomerKPIs
    financial: DashboardFinancialKPIs


class SalesTimeSeriesPoint(BaseModel):
    bucket_date: date
    transactions_count: int
    gross_sales: Decimal
    discounts: Decimal
    taxes: Decimal


class SalesByPaymentMethodItem(BaseModel):
    payment_method: str
    transactions_count: int
    amount_collected: Decimal


class TopProductSalesItem(BaseModel):
    product_id: uuid.UUID
    sku: str
    product_name: str
    quantity_sold: int
    revenue: Decimal


class SalesByCategoryItem(BaseModel):
    category_id: uuid.UUID | None = None
    category_name: str
    quantity_sold: int
    revenue: Decimal


class SalesByCustomerItem(BaseModel):
    customer_id: uuid.UUID | None = None
    customer_name: str
    orders_count: int
    gross_sales: Decimal


class SalesReportResponse(BaseModel):
    period: DateRangeMeta
    group_by: ReportGroupBy
    transactions_count: int
    subtotal: Decimal
    discounts: Decimal
    taxes: Decimal
    gross_sales: Decimal
    accepted_returns: Decimal
    net_sales: Decimal
    average_order_value: Decimal
    payments_collected: Decimal
    refunds_recorded: Decimal
    outstanding_receivables: Decimal
    time_series: list[SalesTimeSeriesPoint]
    by_payment_method: list[SalesByPaymentMethodItem]
    by_payment_status: dict[str, int]
    top_products_by_quantity: list[TopProductSalesItem]
    top_products_by_revenue: list[TopProductSalesItem]
    by_category: list[SalesByCategoryItem]
    by_customer: list[SalesByCustomerItem]


class CategoryValuationItem(BaseModel):
    category_id: uuid.UUID | None = None
    category_name: str
    product_count: int
    total_units: int
    valuation_cost: Decimal
    estimated_retail_value: Decimal


class MovementPeriodSummary(BaseModel):
    received_units: int
    sold_units: int
    returned_units: int
    adjusted_net_units: int


class InventoryReportProductItem(BaseModel):
    product_id: uuid.UUID
    sku: str
    name: str
    category_name: str | None = None
    current_stock: int
    min_stock_threshold: int
    purchase_price: Decimal
    selling_price: Decimal
    valuation_cost: Decimal
    stock_status: str


class InventoryReportResponse(BaseModel):
    period: DateRangeMeta
    summary: InventorySummaryResponse
    archived_products_count: int
    zero_cost_stocked_products_count: int
    movement_summary: MovementPeriodSummary
    by_category: list[CategoryValuationItem]
    low_stock_products: list[InventoryReportProductItem]
    out_of_stock_products: list[InventoryReportProductItem]
    no_recent_movement_products: list[InventoryReportProductItem]
    products: list[InventoryReportProductItem]


class PurchaseBySupplierItem(BaseModel):
    supplier_id: uuid.UUID
    supplier_name: str
    purchase_count: int
    ordered_value: Decimal
    received_value: Decimal


class PurchaseReceivedByProductItem(BaseModel):
    product_id: uuid.UUID
    sku: str
    product_name: str
    received_quantity: int
    received_value: Decimal


class PurchaseTrendPoint(BaseModel):
    order_date: date
    purchase_count: int
    ordered_value: Decimal


class PurchaseReportResponse(BaseModel):
    period: DateRangeMeta
    purchase_count: int
    ordered_value: Decimal
    received_value: Decimal
    outstanding_value: Decimal
    partially_received_count: int
    cancelled_count: int
    by_status: dict[str, int]
    by_supplier: list[PurchaseBySupplierItem]
    received_by_product: list[PurchaseReceivedByProductItem]
    trends: list[PurchaseTrendPoint]


class ProductAnalyticsItem(BaseModel):
    product_id: uuid.UUID
    sku: str
    name: str
    category_name: str | None = None
    current_stock: int
    min_stock_threshold: int
    quantity_sold: int
    revenue: Decimal


class ProductReportResponse(BaseModel):
    period: DateRangeMeta
    best_selling: list[ProductAnalyticsItem]
    slow_moving: list[ProductAnalyticsItem]
    no_sales_in_period: list[ProductAnalyticsItem]
    low_stock: list[ProductAnalyticsItem]
    category_performance: list[SalesByCategoryItem]


class CustomerAnalyticsItem(BaseModel):
    customer_id: uuid.UUID | None = None
    customer_name: str
    orders_count: int
    gross_sales: Decimal
    average_order_value: Decimal
    outstanding_balance: Decimal


class CustomerReportResponse(BaseModel):
    period: DateRangeMeta
    total_active_customers: int
    new_customers: int
    returning_customers: int
    top_customers: list[CustomerAnalyticsItem]
