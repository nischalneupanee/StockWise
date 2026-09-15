import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class Business(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered business profile (single-business deployment)."""

    __tablename__ = "businesses"
    __table_args__ = (CheckConstraint("singleton_guard = true", name="singleton_guard_true"),)

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tax_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True
    )
    singleton_guard: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True, unique=True
    )

    settings: Mapped["BusinessSetting"] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
        uselist=False,
    )
    users: Mapped[list["User"]] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
    )


class BusinessSetting(UUIDPrimaryKeyMixin, Base):
    """1:1 business configuration for currency, tax, invoicing, and stock defaults."""

    __tablename__ = "business_settings"
    __table_args__ = (
        CheckConstraint(
            "default_tax_rate >= 0 AND default_tax_rate <= 100",
            name="default_tax_rate_range",
        ),
        CheckConstraint("next_invoice_seq >= 1", name="next_invoice_seq_positive"),
        CheckConstraint("next_purchase_seq >= 1", name="next_purchase_seq_positive"),
        CheckConstraint("next_receipt_seq >= 1", name="next_receipt_seq_positive"),
        CheckConstraint("next_return_seq >= 1", name="next_return_seq_positive"),
        CheckConstraint(
            "next_supplier_payment_seq >= 1",
            name="next_supplier_payment_seq_positive",
        ),
        CheckConstraint(
            "next_supplier_return_seq >= 1",
            name="next_supplier_return_seq_positive",
        ),
        CheckConstraint(
            "default_low_stock_threshold >= 0",
            name="default_low_stock_threshold_non_negative",
        ),
        CheckConstraint("default_lead_time_days >= 0", name="default_lead_time_non_negative"),
        CheckConstraint("review_period_days >= 1", name="review_period_positive"),
        CheckConstraint("safety_stock_days >= 0", name="safety_stock_days_non_negative"),
        CheckConstraint("slow_moving_days >= 1", name="slow_moving_days_positive"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    currency_code: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="NPR", default="NPR"
    )
    currency_symbol: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="Rs.", default="Rs."
    )
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="Asia/Kathmandu",
        default="Asia/Kathmandu",
    )
    default_tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        server_default="0.00",
        default=Decimal("0.00"),
    )
    invoice_prefix: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="INV", default="INV"
    )
    next_invoice_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    next_purchase_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    next_receipt_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    next_return_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    next_supplier_payment_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    next_supplier_return_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )
    default_low_stock_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="10", default=10
    )
    default_lead_time_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="7", default=7
    )
    review_period_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="14", default=14
    )
    safety_stock_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="3", default=3
    )
    slow_moving_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="30", default=30
    )
    invoice_footer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    business: Mapped["Business"] = relationship(back_populates="settings")
