import uuid
from datetime import datetime
from decimal import Decimal
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator

_VALID_TIMEZONES = available_timezones()


class BusinessSettingsResponse(BaseModel):
    """Combined safe business profile and operational settings."""

    business_id: uuid.UUID
    business_name: str
    business_email: EmailStr | None = None
    business_phone: str | None = None
    business_address: str | None = None
    logo_url: str | None = None
    tax_id: str | None = None
    currency_code: str
    currency_symbol: str
    timezone: str
    default_tax_rate: Decimal
    invoice_prefix: str
    next_invoice_seq: int
    default_low_stock_threshold: int
    invoice_footer_note: str | None = None
    updated_at: datetime


class BusinessSettingsUpdateRequest(BaseModel):
    """Admin-only updates to business profile and operational settings."""

    business_name: str | None = Field(default=None, min_length=2, max_length=150)
    business_email: EmailStr | None = None
    business_phone: str | None = Field(default=None, max_length=30)
    business_address: str | None = Field(default=None, max_length=500)
    logo_url: str | None = Field(default=None, max_length=500)
    tax_id: str | None = Field(default=None, max_length=50)
    currency_code: str | None = Field(default=None, min_length=3, max_length=10)
    currency_symbol: str | None = Field(default=None, min_length=1, max_length=10)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    default_tax_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    invoice_prefix: str | None = Field(default=None, min_length=1, max_length=20)
    default_low_stock_threshold: int | None = Field(default=None, ge=0, le=100000)
    invoice_footer_note: str | None = Field(default=None, max_length=1000)

    @field_validator("currency_code")
    @classmethod
    def normalize_currency_code(cls, value: str | None) -> str | None:
        if value is not None:
            return value.strip().upper()
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in _VALID_TIMEZONES:
            raise ValueError(f"Invalid IANA timezone: '{value}'.")
        return value

    @field_validator("invoice_prefix")
    @classmethod
    def normalize_invoice_prefix(cls, value: str | None) -> str | None:
        if value is not None:
            cleaned = value.strip().upper()
            if not cleaned:
                raise ValueError("Invoice prefix cannot be blank.")
            return cleaned
        return value
