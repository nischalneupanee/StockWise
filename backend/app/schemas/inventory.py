import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AdjustmentMode(StrEnum):
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"
    SET = "SET"


class StockAdjustmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    mode: AdjustmentMode
    quantity: int = Field(..., ge=0, le=10_000_000)
    reason: str = Field(..., min_length=2, max_length=255)
    reference: str | None = Field(default=None, max_length=100)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_quantity_by_mode(self) -> "StockAdjustmentRequest":
        if self.mode in {AdjustmentMode.INCREASE, AdjustmentMode.DECREASE} and self.quantity <= 0:
            raise ValueError("Quantity must be greater than zero for INCREASE and DECREASE.")
        return self


class InventoryOverviewItem(BaseModel):
    product_id: uuid.UUID
    name: str
    sku: str
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    current_stock: int
    min_stock_threshold: int
    purchase_price: Decimal
    selling_price: Decimal
    stock_status: str
    unit: str


class InventorySummaryResponse(BaseModel):
    total_active_products: int
    total_units_in_stock: int
    low_stock_count: int
    out_of_stock_count: int
    inventory_valuation_cost: Decimal
    estimated_retail_value: Decimal


class InventoryMovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str | None = None
    product_sku: str | None = None
    movement_type: str
    quantity_change: int
    previous_quantity: int
    new_quantity: int
    unit_cost_snapshot: Decimal | None = None
    reference_type: str | None = None
    reference_id: uuid.UUID | None = None
    reason: str | None = None
    actor_id: uuid.UUID | None = None
    idempotency_key: str | None = None
    created_at: datetime


class StockAdjustmentResponse(BaseModel):
    product_id: uuid.UUID
    sku: str
    previous_quantity: int
    new_quantity: int
    quantity_change: int
    movement: InventoryMovementResponse
