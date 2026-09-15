import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.sale import (
    PaymentMethod,
    PaymentStatus,
    RefundStatus,
    ReturnStatus,
    SaleStatus,
)


class SaleItemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(..., gt=0, le=10_000_000)
    unit_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class SaleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    notes: str | None = Field(default=None, max_length=2000)
    items: list[SaleItemCreateRequest] = Field(..., min_length=1)


class SaleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None = None
    discount_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    tax_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    notes: str | None = Field(default=None, max_length=2000)
    items: list[SaleItemCreateRequest] | None = Field(default=None, min_length=1)


class InitialPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(..., gt=Decimal("0.00"))
    payment_method: PaymentMethod
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)


class SaleCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initial_payment: InitialPaymentRequest | None = None


class SaleCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=2, max_length=1000)
    refund_collected_payments: bool = False
    refund_method: PaymentMethod | None = None
    refund_reference: str | None = Field(default=None, max_length=120)


class PaymentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(..., gt=Decimal("0.00"))
    payment_method: PaymentMethod
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    sale_id: uuid.UUID
    amount: Decimal
    payment_method: PaymentMethod
    reference_number: str | None = None
    notes: str | None = None
    recorded_by: uuid.UUID
    paid_at: datetime


class ReturnItemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sale_item_id: uuid.UUID
    quantity_returned: int = Field(..., gt=0, le=10_000_000)
    restock_eligible: bool
    reason: str | None = Field(default=None, max_length=255)


class ReturnCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=2, max_length=1000)
    items: list[ReturnItemCreateRequest] = Field(..., min_length=1)
    issue_refund: bool = False
    refund_method: PaymentMethod | None = None
    refund_reference: str | None = Field(default=None, max_length=120)


class ReturnItemResponse(BaseModel):
    id: uuid.UUID
    sale_item_id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    sku_snapshot: str
    quantity_returned: int
    unit_price_snapshot: Decimal
    unit_cost_snapshot: Decimal
    refund_amount: Decimal
    restock_eligible: bool
    reason: str | None = None


class ReturnResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    sale_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    return_number: str
    status: ReturnStatus
    reason: str
    refund_amount: Decimal
    processed_by: uuid.UUID
    processed_at: datetime
    created_at: datetime
    items: list[ReturnItemResponse] = []


class RefundCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_id: uuid.UUID | None = None
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    refund_method: PaymentMethod
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    sale_id: uuid.UUID
    return_id: uuid.UUID | None = None
    amount: Decimal
    refund_method: PaymentMethod
    status: RefundStatus
    reference_number: str | None = None
    notes: str | None = None
    recorded_by: uuid.UUID
    refunded_at: datetime


class SaleItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    sku_snapshot: str
    quantity: int
    unit_price: Decimal
    unit_cost: Decimal
    discount_amount: Decimal
    line_subtotal: Decimal
    line_total: Decimal


class SaleResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    invoice_number: str | None = None
    status: SaleStatus
    payment_status: PaymentStatus
    subtotal: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    amount_paid: Decimal
    amount_refunded: Decimal
    outstanding_balance: Decimal
    notes: str | None = None
    created_by: uuid.UUID
    completed_by: uuid.UUID | None = None
    cancelled_by: uuid.UUID | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[SaleItemResponse] = []


class SaleListItemResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    invoice_number: str | None = None
    status: SaleStatus
    payment_status: PaymentStatus
    grand_total: Decimal
    amount_paid: Decimal
    completed_at: datetime | None = None
    created_at: datetime


class InvoiceResponse(BaseModel):
    invoice_number: str
    issued_at: datetime
    currency_code: str
    currency_symbol: str
    business_name: str
    business_email: str | None = None
    business_phone: str | None = None
    business_address: str | None = None
    business_tax_id: str | None = None
    customer_name: str
    customer_phone: str | None = None
    customer_email: str | None = None
    customer_address: str | None = None
    status: SaleStatus
    payment_status: PaymentStatus
    subtotal: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    amount_paid: Decimal
    amount_refunded: Decimal
    outstanding_balance: Decimal
    notes: str | None = None
    footer_note: str | None = None
    items: list[SaleItemResponse] = []


class SalesSummaryResponse(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    total_sales_count: int
    completed_sales_count: int
    cancelled_sales_count: int
    gross_sales_value: Decimal
    total_discounts: Decimal
    total_taxes: Decimal
    net_sales_value: Decimal
    amount_collected: Decimal
    outstanding_receivables: Decimal
    total_refunded: Decimal
    returned_sales_value: Decimal
    sales_by_payment_status: dict[str, int]
