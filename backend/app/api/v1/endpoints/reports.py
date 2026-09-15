from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.reporting import (
    CustomerReportResponse,
    ExportFormat,
    InventoryReportResponse,
    ProductReportResponse,
    PurchaseReportResponse,
    ReportGroupBy,
    SalesReportResponse,
)
from app.services import reporting_service
from app.utils.date_range import DatePreset
from app.utils.exports import generate_report_pdf_response, stream_csv_response

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/sales", response_model=SalesReportResponse)
async def get_sales_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    group_by: ReportGroupBy = Query(default=ReportGroupBy.DAY),
    current_user: User = Depends(require_permission(Permission.REPORTS_SALES_READ)),
    db: AsyncSession = Depends(get_db),
) -> SalesReportResponse:
    return await reporting_service.get_sales_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        group_by=group_by,
    )


@router.get("/sales/export")
async def export_sales_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    group_by: ReportGroupBy = Query(default=ReportGroupBy.DAY),
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.REPORTS_SALES_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await reporting_service.get_sales_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        group_by=group_by,
    )
    headers = ["Date", "Transactions", "Gross Sales", "Discounts", "Taxes"]
    rows = [
        [p.bucket_date.isoformat(), p.transactions_count, p.gross_sales, p.discounts, p.taxes]
        for p in report.time_series
    ]
    if export_format == ExportFormat.PDF:
        return generate_report_pdf_response(
            filename=f"sales-report-{report.period.start_date}.pdf",
            title="StockWise Sales Report",
            subtitle=(
                f"Period: {report.period.start_date} to {report.period.end_date} "
                f"({report.period.timezone})"
            ),
            headers=headers,
            rows=rows,
        )
    return stream_csv_response(
        filename=f"sales-report-{report.period.start_date}.csv",
        headers=headers,
        rows=rows,
    )


@router.get("/inventory", response_model=InventoryReportResponse)
async def get_inventory_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.REPORTS_INVENTORY_READ)),
    db: AsyncSession = Depends(get_db),
) -> InventoryReportResponse:
    return await reporting_service.get_inventory_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/inventory/export")
async def export_inventory_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.REPORTS_INVENTORY_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await reporting_service.get_inventory_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )
    headers = [
        "SKU",
        "Product Name",
        "Category",
        "Stock",
        "Min Threshold",
        "Purchase Cost",
        "Selling Price",
        "Valuation Cost",
        "Status",
    ]
    rows = [
        [
            p.sku,
            p.name,
            p.category_name or "Uncategorized",
            p.current_stock,
            p.min_stock_threshold,
            p.purchase_price,
            p.selling_price,
            p.valuation_cost,
            p.stock_status,
        ]
        for p in report.products
    ]
    if export_format == ExportFormat.PDF:
        return generate_report_pdf_response(
            filename=f"inventory-report-{report.period.end_date}.pdf",
            title="StockWise Inventory Valuation Report",
            subtitle=f"As of {report.period.end_date} ({report.period.timezone})",
            headers=headers,
            rows=rows,
        )
    return stream_csv_response(
        filename=f"inventory-report-{report.period.end_date}.csv",
        headers=headers,
        rows=rows,
    )


@router.get("/purchases", response_model=PurchaseReportResponse)
async def get_purchase_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.REPORTS_PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseReportResponse:
    return await reporting_service.get_purchase_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/purchases/export")
async def export_purchase_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.REPORTS_PURCHASES_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await reporting_service.get_purchase_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )
    headers = ["Supplier", "Purchase Count", "Ordered Value", "Received Value"]
    rows = [
        [s.supplier_name, s.purchase_count, s.ordered_value, s.received_value]
        for s in report.by_supplier
    ]
    if export_format == ExportFormat.PDF:
        return generate_report_pdf_response(
            filename=f"purchases-report-{report.period.start_date}.pdf",
            title="StockWise Purchasing Report",
            subtitle=f"Period: {report.period.start_date} to {report.period.end_date}",
            headers=headers,
            rows=rows,
        )
    return stream_csv_response(
        filename=f"purchases-report-{report.period.start_date}.csv",
        headers=headers,
        rows=rows,
    )


@router.get("/products", response_model=ProductReportResponse)
async def get_product_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.REPORTS_PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> ProductReportResponse:
    return await reporting_service.get_product_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/products/export")
async def export_product_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.REPORTS_PRODUCTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await reporting_service.get_product_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )
    headers = ["SKU", "Product Name", "Category", "Stock", "Quantity Sold", "Revenue"]
    rows = [
        [
            p.sku,
            p.name,
            p.category_name or "Uncategorized",
            p.current_stock,
            p.quantity_sold,
            p.revenue,
        ]
        for p in report.best_selling
    ]
    if export_format == ExportFormat.PDF:
        return generate_report_pdf_response(
            filename=f"products-report-{report.period.start_date}.pdf",
            title="StockWise Product Performance Report",
            subtitle=f"Period: {report.period.start_date} to {report.period.end_date}",
            headers=headers,
            rows=rows,
        )
    return stream_csv_response(
        filename=f"products-report-{report.period.start_date}.csv",
        headers=headers,
        rows=rows,
    )


@router.get("/customers", response_model=CustomerReportResponse)
async def get_customer_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.REPORTS_CUSTOMERS_READ)),
    db: AsyncSession = Depends(get_db),
) -> CustomerReportResponse:
    return await reporting_service.get_customer_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/customers/export")
async def export_customer_report(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    _: User = Depends(require_permission(Permission.REPORTS_EXPORT)),
    current_user: User = Depends(require_permission(Permission.REPORTS_CUSTOMERS_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await reporting_service.get_customer_report(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )
    headers = ["Customer Name", "Orders Count", "Gross Sales", "AOV", "Outstanding Balance"]
    rows = [
        [
            c.customer_name,
            c.orders_count,
            c.gross_sales,
            c.average_order_value,
            c.outstanding_balance,
        ]
        for c in report.top_customers
    ]
    if export_format == ExportFormat.PDF:
        return generate_report_pdf_response(
            filename=f"customers-report-{report.period.start_date}.pdf",
            title="StockWise Customer Performance Report",
            subtitle=f"Period: {report.period.start_date} to {report.period.end_date}",
            headers=headers,
            rows=rows,
        )
    return stream_csv_response(
        filename=f"customers-report-{report.period.start_date}.csv",
        headers=headers,
        rows=rows,
    )
