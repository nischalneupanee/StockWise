import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.exceptions import StockWiseError
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.supplier_finance import (
    SupplierCreditStatus,
    SupplierPaymentStatus,
    SupplierReturnStatus,
)
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.reporting import ExportFormat
from app.schemas.supplier_finance import (
    PurchaseFinancialSummaryResponse,
    SupplierFinancialSummaryResponse,
    SupplierPaymentCreateRequest,
    SupplierPaymentResponse,
    SupplierPaymentReverseRequest,
    SupplierReturnCancelRequest,
    SupplierReturnCreateRequest,
    SupplierReturnCreditDecisionRequest,
    SupplierReturnResponse,
    SupplierReturnUpdateRequest,
    SupplierStatementResponse,
)
from app.services import supplier_finance_service
from app.utils.exports import generate_supplier_statement_pdf_response, stream_csv_response

router = APIRouter(tags=["Supplier Finance"])


def _require_idempotency_key(key: str | None) -> str:
    if not key or not key.strip():
        raise StockWiseError(
            message="Idempotency-Key header is required for this operation.",
            code="MISSING_IDEMPOTENCY_KEY",
            status_code=400,
        )
    cleaned = key.strip()
    if len(cleaned) > 64:
        raise StockWiseError(
            message="Idempotency-Key header must be at most 64 characters.",
            code="INVALID_IDEMPOTENCY_KEY",
            status_code=400,
        )
    return cleaned


@router.get(
    "/suppliers/{supplier_id}/financial-summary",
    response_model=SupplierFinancialSummaryResponse,
)
async def get_supplier_financial_summary(
    supplier_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> SupplierFinancialSummaryResponse:
    return await supplier_finance_service.get_supplier_financial_summary(
        db, current_user.business_id, supplier_id
    )


@router.get(
    "/suppliers/{supplier_id}/statement",
    response_model=SupplierStatementResponse,
)
async def get_supplier_statement(
    supplier_id: uuid.UUID,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> SupplierStatementResponse:
    return await supplier_finance_service.get_supplier_statement(
        db,
        current_user.business_id,
        supplier_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )


@router.get("/suppliers/{supplier_id}/statement/export")
async def export_supplier_statement(
    supplier_id: uuid.UUID,
    export_format: ExportFormat = Query(default=ExportFormat.CSV, alias="format"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    (
        business,
        supplier,
        currency_code,
        opening_balance,
        closing_balance,
        entries,
    ) = await supplier_finance_service.get_supplier_statement_data(
        db,
        current_user.business_id,
        supplier_id,
        start_date=start_date,
        end_date=end_date,
    )

    slug = re.sub(r"[^a-z0-9]+", "-", supplier.name.lower()).strip("-") or "supplier"
    if start_date and end_date:
        period_slug = f"{start_date.isoformat()}_to_{end_date.isoformat()}"
        period_label = f"{start_date.isoformat()} to {end_date.isoformat()}"
    elif start_date:
        period_slug = f"from_{start_date.isoformat()}"
        period_label = f"From {start_date.isoformat()}"
    elif end_date:
        period_slug = f"until_{end_date.isoformat()}"
        period_label = f"Until {end_date.isoformat()}"
    else:
        period_slug = "all-dates"
        period_label = "All dates"

    if export_format == ExportFormat.PDF:
        biz_contact = (
            " · ".join(p for p in [business.email, business.phone, business.address] if p)
            if business
            else None
        )
        sup_contact = (
            " · ".join(
                p
                for p in [
                    supplier.contact_person,
                    supplier.email,
                    supplier.phone,
                    supplier.address,
                ]
                if p
            )
            or None
        )
        pdf_rows = [
            [
                e.entry_date.isoformat(),
                e.reference_number,
                e.entry_type,
                e.description,
                f"{e.amount:.2f}" if e.direction == "INCREASE" else "",
                f"{e.amount:.2f}" if e.direction == "DECREASE" else "",
                f"{e.running_balance:.2f}",
            ]
            for e in entries
        ]
        return generate_supplier_statement_pdf_response(
            filename=f"supplier-statement-{slug}-{period_slug}.pdf",
            business_name=business.name if business else "StockWise",
            business_contact=biz_contact,
            supplier_name=supplier.name,
            supplier_contact=sup_contact,
            date_range_label=period_label,
            currency_code=currency_code,
            opening_balance=f"{opening_balance:.2f}",
            closing_balance=f"{closing_balance:.2f}",
            rows=pdf_rows,
        )

    csv_headers = [
        "Date",
        "Reference",
        "Type",
        "Description",
        "Currency",
        "Increase",
        "Decrease",
        "Running Balance",
    ]
    csv_rows: list[list[object]] = [
        [
            start_date.isoformat() if start_date else "",
            "OPENING",
            "OPENING_BALANCE",
            f"Opening balance ({period_label})",
            currency_code,
            "",
            "",
            opening_balance,
        ]
    ]
    for e in entries:
        csv_rows.append(
            [
                e.entry_date.isoformat(),
                e.reference_number,
                e.entry_type,
                e.description,
                currency_code,
                e.amount if e.direction == "INCREASE" else "",
                e.amount if e.direction == "DECREASE" else "",
                e.running_balance,
            ]
        )
    csv_rows.append(
        [
            end_date.isoformat() if end_date else "",
            "CLOSING",
            "CLOSING_BALANCE",
            f"Closing balance ({period_label})",
            currency_code,
            "",
            "",
            closing_balance,
        ]
    )
    return stream_csv_response(
        filename=f"supplier-statement-{slug}-{period_slug}.csv",
        headers=csv_headers,
        rows=csv_rows,
    )


@router.get(
    "/purchases/{purchase_id}/financial-summary",
    response_model=PurchaseFinancialSummaryResponse,
)
async def get_purchase_financial_summary(
    purchase_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PurchaseFinancialSummaryResponse:
    return await supplier_finance_service.get_purchase_financial_summary(
        db, current_user.business_id, purchase_id
    )


@router.post(
    "/supplier-payments",
    response_model=SupplierPaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_supplier_payment(
    payload: SupplierPaymentCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierPaymentResponse:
    key = _require_idempotency_key(idempotency_key)
    return await supplier_finance_service.create_supplier_payment(
        db,
        current_user,
        payload,
        idempotency_key=key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/supplier-payments", response_model=PaginatedResponse[SupplierPaymentResponse])
async def list_supplier_payments(
    supplier_id: uuid.UUID | None = Query(default=None),
    purchase_id: uuid.UUID | None = Query(default=None),
    status_filter: SupplierPaymentStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SupplierPaymentResponse]:
    return await supplier_finance_service.list_supplier_payments(
        db,
        current_user.business_id,
        supplier_id=supplier_id,
        purchase_id=purchase_id,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.get("/supplier-payments/{payment_id}", response_model=SupplierPaymentResponse)
async def get_supplier_payment(
    payment_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> SupplierPaymentResponse:
    return await supplier_finance_service.get_supplier_payment(
        db, current_user.business_id, payment_id
    )


@router.post("/supplier-payments/{payment_id}/reverse", response_model=SupplierPaymentResponse)
async def reverse_supplier_payment(
    payment_id: uuid.UUID,
    payload: SupplierPaymentReverseRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_PAYMENTS_REVERSE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierPaymentResponse:
    key = _require_idempotency_key(idempotency_key)
    return await supplier_finance_service.reverse_supplier_payment(
        db,
        current_user,
        payment_id,
        payload,
        idempotency_key=key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/supplier-returns",
    response_model=SupplierReturnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_supplier_return_draft(
    payload: SupplierReturnCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    return await supplier_finance_service.create_supplier_return_draft(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/supplier-returns", response_model=PaginatedResponse[SupplierReturnResponse])
async def list_supplier_returns(
    supplier_id: uuid.UUID | None = Query(default=None),
    purchase_id: uuid.UUID | None = Query(default=None),
    status_filter: SupplierReturnStatus | None = Query(default=None, alias="status"),
    credit_status_filter: SupplierCreditStatus | None = Query(default=None, alias="credit_status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SupplierReturnResponse]:
    return await supplier_finance_service.list_supplier_returns(
        db,
        current_user.business_id,
        supplier_id=supplier_id,
        purchase_id=purchase_id,
        status_filter=status_filter,
        credit_status_filter=credit_status_filter,
        page=page,
        page_size=page_size,
    )


@router.get("/supplier-returns/{return_id}", response_model=SupplierReturnResponse)
async def get_supplier_return(
    return_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_READ)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    return await supplier_finance_service.get_supplier_return(
        db, current_user.business_id, return_id
    )


@router.patch("/supplier-returns/{return_id}", response_model=SupplierReturnResponse)
async def update_supplier_return_draft(
    return_id: uuid.UUID,
    payload: SupplierReturnUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    return await supplier_finance_service.update_supplier_return_draft(
        db,
        current_user,
        return_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/supplier-returns/{return_id}/complete", response_model=SupplierReturnResponse)
async def complete_supplier_return(
    return_id: uuid.UUID,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    key = _require_idempotency_key(idempotency_key)
    return await supplier_finance_service.complete_supplier_return(
        db,
        current_user,
        return_id,
        idempotency_key=key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/supplier-returns/{return_id}/cancel", response_model=SupplierReturnResponse)
async def cancel_supplier_return_draft(
    return_id: uuid.UUID,
    payload: SupplierReturnCancelRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_RETURNS_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    return await supplier_finance_service.cancel_supplier_return_draft(
        db,
        current_user,
        return_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/supplier-returns/{return_id}/credit-decision",
    response_model=SupplierReturnResponse,
)
async def confirm_supplier_return_credit(
    return_id: uuid.UUID,
    payload: SupplierReturnCreditDecisionRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SUPPLIER_CREDITS_CONFIRM)),
    db: AsyncSession = Depends(get_db),
) -> SupplierReturnResponse:
    return await supplier_finance_service.confirm_supplier_return_credit(
        db,
        current_user,
        return_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )
