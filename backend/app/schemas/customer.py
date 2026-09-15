import re
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.category import EntityStatus
from app.schemas.common import PaginatedResponse

_PHONE_ALLOWED_RE = re.compile(r"^[+\d\s().-]+$")


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_phone(value: str | None) -> str | None:
    cleaned = _normalize_optional_text(value)
    if cleaned is None:
        return None
    if not _PHONE_ALLOWED_RE.match(cleaned):
        raise ValueError("Phone number contains invalid characters.")
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 6 or len(digits) > 15:
        raise ValueError("Phone number must contain between 6 and 15 digits.")
    has_plus = cleaned.startswith("+")
    return f"+{digits}" if has_plus else digits


class CustomerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Customer name cannot be blank.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip().lower()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return _normalize_phone(value)

    @field_validator("address", "notes")
    @classmethod
    def clean_optional_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class CustomerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Customer name cannot be blank.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip().lower()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return _normalize_phone(value)

    @field_validator("address", "notes")
    @classmethod
    def clean_optional_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class CustomerStatusUpdateRequest(BaseModel):
    status: EntityStatus


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    notes: str | None = None
    is_walk_in: bool
    status: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class CustomerStatistics(BaseModel):
    total_completed_sales: int
    gross_sales_total: Decimal
    accepted_returns_total: Decimal
    net_sales_total: Decimal
    average_order_value: Decimal
    payments_collected_total: Decimal
    refunds_recorded_total: Decimal
    outstanding_balance_total: Decimal
    last_purchase_at: datetime | None = None


class CustomerPurchaseHistoryItem(BaseModel):
    id: uuid.UUID
    invoice_number: str | None = None
    status: str
    payment_status: str
    grand_total: Decimal
    amount_paid: Decimal
    amount_refunded: Decimal
    outstanding_balance: Decimal
    completed_at: datetime | None = None
    created_at: datetime


class CustomerHistoryResponse(BaseModel):
    customer: CustomerResponse
    statistics: CustomerStatistics
    recent_sales: PaginatedResponse[CustomerPurchaseHistoryItem]
