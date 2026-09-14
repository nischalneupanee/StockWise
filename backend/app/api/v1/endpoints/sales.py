import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.sale import PaymentStatus, SaleStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.sale import (
    InvoiceResponse,
    PaymentCreateRequest,
    PaymentResponse,
    RefundCreateRequest,
    RefundResponse,
    ReturnCreateRequest,
    ReturnResponse,
    SaleCancelRequest,
    SaleCompleteRequest,
    SaleCreateRequest,
    SaleListItemResponse,
    SaleResponse,
    SalesSummaryResponse,
    SaleUpdateRequest,
)
from app.services import sales_service
from app.utils.invoice_pdf import generate_invoice_pdf

router = APIRouter(prefix="/sales", tags=["Sales"])


@router.get("/summary", response_model=SalesSummaryResponse)
async def get_sales_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.SALES_SUMMARY_READ)),
    db: AsyncSession = Depends(get_db),
) -> SalesSummaryResponse:
    return await sales_service.get_sales_summary(
        db,
        current_user.business_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.post("", response_model=SaleResponse, status_code=status.HTTP_201_CREATED)
async def create_draft_sale(
    payload: SaleCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SALES_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> SaleResponse:
    return await sales_service.create_draft_sale(
        db,
        current_user,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=PaginatedResponse[SaleListItemResponse])
async def list_sales(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=150),
    status_filter: SaleStatus | None = Query(default=None, alias="status"),
    payment_status: PaymentStatus | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    sort_by: Literal[
        "created_at", "completed_at", "grand_total", "invoice_number"
    ] = Query(default="created_at"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    current_user: User = Depends(require_permission(Permission.SALES_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SaleListItemResponse]:
    return await sales_service.list_sales(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        status_filter=status_filter,
        payment_status_filter=payment_status,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.SALES_READ)),
    db: AsyncSession = Depends(get_db),
) -> SaleResponse:
    return await sales_service.get_sale(db, current_user.business_id, sale_id)


@router.patch("/{sale_id}", response_model=SaleResponse)
async def update_draft_sale(
    sale_id: uuid.UUID,
    payload: SaleUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SALES_UPDATE)),
    db: AsyncSession = Depends(get_db),
) -> SaleResponse:
    return await sales_service.update_draft_sale(
        db,
        current_user,
        sale_id,
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/{sale_id}/complete", response_model=SaleResponse)
async def complete_sale(
    sale_id: uuid.UUID,
    payload: SaleCompleteRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.SALES_COMPLETE)),
    db: AsyncSession = Depends(get_db),
) -> SaleResponse:
    return await sales_service.complete_sale(
        db,
        current_user,
        sale_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post("/{sale_id}/cancel", response_model=SaleResponse)
async def cancel_sale(
    sale_id: uuid.UUID,
    payload: SaleCancelRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.SALES_CANCEL)),
    db: AsyncSession = Depends(get_db),
) -> SaleResponse:
    return await sales_service.cancel_sale(
        db,
        current_user,
        sale_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/{sale_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_payment(
    sale_id: uuid.UUID,
    payload: PaymentCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.PAYMENTS_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> PaymentResponse:
    return await sales_service.record_payment(
        db,
        current_user,
        sale_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/{sale_id}/payments", response_model=list[PaymentResponse])
async def list_payments(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PAYMENTS_READ)),
    db: AsyncSession = Depends(get_db),
) -> list[PaymentResponse]:
    return await sales_service.list_payments(db, current_user.business_id, sale_id)


@router.get("/{sale_id}/invoice", response_model=InvoiceResponse)
async def get_invoice(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: AsyncSession = Depends(get_db),
) -> InvoiceResponse:
    invoice, _ = await sales_service.get_invoice_data(
        db, current_user.business_id, sale_id
    )
    return invoice


@router.get("/{sale_id}/invoice/pdf")
async def get_invoice_pdf(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    invoice, tz_name = await sales_service.get_invoice_data(
        db, current_user.business_id, sale_id
    )
    pdf_bytes = generate_invoice_pdf(invoice, timezone_name=tz_name)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{invoice.invoice_number}.pdf"'
        },
    )


@router.post(
    "/{sale_id}/returns",
    response_model=ReturnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_return(
    sale_id: uuid.UUID,
    payload: ReturnCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.RETURNS_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> ReturnResponse:
    return await sales_service.create_return(
        db,
        current_user,
        sale_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/{sale_id}/returns", response_model=list[ReturnResponse])
async def list_sale_returns(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.RETURNS_READ)),
    db: AsyncSession = Depends(get_db),
) -> list[ReturnResponse]:
    return await sales_service.list_sale_returns(db, current_user.business_id, sale_id)


@router.post(
    "/{sale_id}/refunds",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_refund(
    sale_id: uuid.UUID,
    payload: RefundCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(Permission.REFUNDS_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> RefundResponse:
    return await sales_service.record_refund(
        db,
        current_user,
        sale_id,
        payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.client.host if request.client else None,
    )


@router.get("/{sale_id}/refunds", response_model=list[RefundResponse])
async def list_refunds(
    sale_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.REFUNDS_READ)),
    db: AsyncSession = Depends(get_db),
) -> list[RefundResponse]:
    return await sales_service.list_refunds(db, current_user.business_id, sale_id)
