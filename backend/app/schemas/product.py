import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.category import EntityStatus


class ProductCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    sku: str = Field(..., min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    category_id: uuid.UUID | None = None
    purchase_price: Decimal = Field(..., ge=Decimal("0.00"))
    selling_price: Decimal = Field(..., ge=Decimal("0.00"))
    min_stock_threshold: int | None = Field(default=None, ge=0, le=1_000_000)
    unit: str = Field(default="pcs", min_length=1, max_length=30)
    image_url: str | None = Field(default=None, max_length=500)
    opening_stock: int = Field(default=0, ge=0, le=10_000_000)

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("SKU cannot be blank.")
        return cleaned

    @field_validator("barcode")
    @classmethod
    def normalize_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProductUpdateRequest(BaseModel):
    """Explicit update schema forbidding direct stock or business_id edits."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    category_id: uuid.UUID | None = None
    purchase_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    selling_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    min_stock_threshold: int | None = Field(default=None, ge=0, le=1_000_000)
    unit: str | None = Field(default=None, min_length=1, max_length=30)
    image_url: str | None = Field(default=None, max_length=500)

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("SKU cannot be blank.")
        return cleaned

    @field_validator("barcode")
    @classmethod
    def normalize_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProductStatusUpdateRequest(BaseModel):
    status: EntityStatus


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    name: str
    description: str | None = None
    sku: str
    barcode: str | None = None
    purchase_price: Decimal
    selling_price: Decimal
    current_stock: int
    min_stock_threshold: int
    unit: str
    image_url: str | None = None
    status: str
    stock_status: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
