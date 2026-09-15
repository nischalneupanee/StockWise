import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.category import EntityStatus


class SupplierCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    contact_person: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    tax_reference: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)


class SupplierUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    contact_person: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    tax_reference: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)


class SupplierStatusUpdateRequest(BaseModel):
    status: EntityStatus


class SupplierResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    contact_person: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    tax_reference: str | None = None
    notes: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
    outstanding_payable: Decimal = Decimal("0.00")
    last_purchase_date: date | None = None
