import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.supplier_finance import (
    PurchaseFinancialStatus,
    SupplierCreditStatus,
    SupplierPaymentMethod,
    SupplierPaymentStatus,
    SupplierReturnStatus,
)


class SupplierFinancialSummaryResponse(BaseModel):
    supplier_id: uuid.UUID
    supplier_name: str
    currency_code: str
    gross_received_purchase_value: Decimal
    accepted_supplier_credits: Decimal
    pending_expected_credits: Decimal
    net_purchase_liability: Decimal
    payments_made: Decimal
    outstanding_payable: Decimal
    purchase_count: int
    last_purchase_date: date | None = None
    last_payment_date: date | None = None


class PurchaseItemFinancialBreakdown(BaseModel):
    purchase_item_id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    sku_snapshot: str
    ordered_quantity: int
    received_quantity: int
    returned_quantity: int
    net_received_quantity: int
    returnable_quantity: int
    available_stock: int
    unit_cost: Decimal
    received_value: Decimal


class PurchaseFinancialSummaryResponse(BaseModel):
    purchase_id: uuid.UUID
    purchase_number: str
    supplier_id: uuid.UUID
    supplier_name: str
    purchase_status: str
    financial_status: PurchaseFinancialStatus
    ordered_quantity: int
    received_quantity: int
    returned_quantity: int
    net_received_quantity: int
    received_purchase_value: Decimal
    accepted_supplier_credits: Decimal
    pending_expected_credits: Decimal
    net_purchase_liability: Decimal
    payments_allocated: Decimal
    outstanding_payable: Decimal
    items: list[PurchaseItemFinancialBreakdown] = []


class SupplierPaymentAllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_id: uuid.UUID
    allocated_amount: Decimal = Field(..., gt=Decimal("0.00"))


class SupplierPaymentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    payment_date: date
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    payment_method: SupplierPaymentMethod
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    allocations: list[SupplierPaymentAllocationRequest] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_allocations_sum(self) -> "SupplierPaymentCreateRequest":
        purchase_ids = [a.purchase_id for a in self.allocations]
        if len(purchase_ids) != len(set(purchase_ids)):
            raise ValueError("Duplicate purchase_id in payment allocations.")
        total_alloc = sum((a.allocated_amount for a in self.allocations), Decimal("0.00"))
        if total_alloc.quantize(Decimal("0.01")) != self.amount.quantize(Decimal("0.01")):
            raise ValueError("Sum of allocations must equal the payment amount.")
        return self


class SupplierPaymentReverseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=2, max_length=1000)


class SupplierPaymentAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    purchase_id: uuid.UUID
    purchase_number: str | None = None
    allocated_amount: Decimal
    created_at: datetime


class SupplierPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str | None = None
    payment_number: str
    payment_date: date
    amount: Decimal
    currency_code: str
    payment_method: str
    reference_number: str | None = None
    notes: str | None = None
    status: SupplierPaymentStatus
    created_by: uuid.UUID
    reversed_by: uuid.UUID | None = None
    reversed_at: datetime | None = None
    reversal_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    allocations: list[SupplierPaymentAllocationResponse] = []


class SupplierReturnItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_item_id: uuid.UUID
    quantity: int = Field(..., gt=0, le=1_000_000)
    reason: str | None = Field(default=None, max_length=255)


class SupplierReturnCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_id: uuid.UUID
    return_date: date
    notes: str | None = Field(default=None, max_length=2000)
    items: list[SupplierReturnItemInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_unique_items(self) -> "SupplierReturnCreateRequest":
        ids = [i.purchase_item_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate purchase_item_id in supplier return items.")
        return self


class SupplierReturnUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[SupplierReturnItemInput] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_unique_items(self) -> "SupplierReturnUpdateRequest":
        if self.items is not None:
            ids = [i.purchase_item_id for i in self.items]
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate purchase_item_id in supplier return items.")
        return self


class SupplierReturnCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=2, max_length=1000)


class SupplierReturnCreditDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["CONFIRMED", "PARTIALLY_ACCEPTED", "REJECTED"]
    accepted_credit_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    reason: str | None = Field(default=None, max_length=1000)


class SupplierReturnItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    purchase_item_id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    sku_snapshot: str
    quantity: int
    unit_cost_snapshot: Decimal
    line_credit_amount: Decimal
    reason: str | None = None


class SupplierReturnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str | None = None
    purchase_id: uuid.UUID
    purchase_number: str | None = None
    return_number: str
    status: SupplierReturnStatus
    credit_status: SupplierCreditStatus
    return_date: date
    expected_credit_amount: Decimal
    accepted_credit_amount: Decimal
    credit_reason: str | None = None
    notes: str | None = None
    created_by: uuid.UUID
    completed_by: uuid.UUID | None = None
    completed_at: datetime | None = None
    cancelled_by: uuid.UUID | None = None
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    credit_confirmed_by: uuid.UUID | None = None
    credit_confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    items: list[SupplierReturnItemResponse] = []


class SupplierStatementEntryResponse(BaseModel):
    entry_date: date
    created_at: datetime
    entry_type: Literal[
        "PURCHASE_RECEIPT",
        "SUPPLIER_CREDIT",
        "SUPPLIER_PAYMENT",
        "PAYMENT_REVERSAL",
    ]
    reference_id: uuid.UUID
    reference_number: str
    description: str
    direction: Literal["INCREASE", "DECREASE"]
    amount: Decimal
    running_balance: Decimal


class SupplierStatementResponse(BaseModel):
    supplier_id: uuid.UUID
    supplier_name: str
    currency_code: str
    opening_balance: Decimal
    closing_balance: Decimal
    items: list[SupplierStatementEntryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
