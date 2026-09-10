import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.purchase import PurchaseStatus


class PurchaseItemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    ordered_quantity: int = Field(..., gt=0, le=10_000_000)
    unit_cost: Decimal = Field(..., ge=Decimal("0.00"))


class PurchaseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    order_date: date
    expected_delivery_date: date | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    notes: str | None = Field(default=None, max_length=2000)
    items: list[PurchaseItemCreateRequest] = Field(..., min_length=1)


class PurchaseUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID | None = None
    order_date: date | None = None
    expected_delivery_date: date | None = None
    discount_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    tax_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    notes: str | None = Field(default=None, max_length=2000)
    items: list[PurchaseItemCreateRequest] | None = Field(default=None, min_length=1)


class PurchaseCancellationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=2, max_length=1000)


class PurchaseItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    sku_snapshot: str
    ordered_quantity: int
    received_quantity: int
    outstanding_quantity: int
    unit_cost: Decimal
    line_subtotal: Decimal
    line_total: Decimal


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str | None = None
    purchase_number: str
    status: PurchaseStatus
    order_date: date
    expected_delivery_date: date | None = None
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    notes: str | None = None
    created_by: uuid.UUID
    ordered_by: uuid.UUID | None = None
    cancelled_by: uuid.UUID | None = None
    ordered_at: datetime | None = None
    received_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[PurchaseItemResponse] = []


class PurchaseListItemResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str | None = None
    purchase_number: str
    status: PurchaseStatus
    order_date: date
    expected_delivery_date: date | None = None
    grand_total: Decimal
    created_at: datetime


class PurchaseReceiptItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_item_id: uuid.UUID
    received_quantity: int = Field(..., gt=0, le=10_000_000)
    actual_unit_cost: Decimal | None = Field(default=None, ge=Decimal("0.00"))


class PurchaseReceiptCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    received_date: date
    supplier_delivery_ref: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[PurchaseReceiptItemRequest] = Field(..., min_length=1)


class PurchaseReceiptItemResponse(BaseModel):
    id: uuid.UUID
    purchase_item_id: uuid.UUID
    product_id: uuid.UUID
    sku_snapshot: str | None = None
    product_name_snapshot: str | None = None
    received_quantity: int
    actual_unit_cost: Decimal
    line_total: Decimal


class PurchaseReceiptResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    purchase_id: uuid.UUID
    purchase_number: str | None = None
    receipt_number: str
    received_date: date
    received_by: uuid.UUID
    supplier_delivery_ref: str | None = None
    notes: str | None = None
    total_received_value: Decimal
    created_at: datetime
    items: list[PurchaseReceiptItemResponse] = []


class PurchaseSummaryResponse(BaseModel):
    total_purchases: int
    draft_count: int
    ordered_count: int
    partially_received_count: int
    received_count: int
    cancelled_count: int
    total_ordered_value: Decimal
    total_received_value: Decimal
    outstanding_quantity: int
