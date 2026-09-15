import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.purchase import Purchase, PurchaseItem
    from app.models.supplier import Supplier


class SupplierPaymentStatus(StrEnum):
    """Lifecycle states for an operational supplier payment."""

    POSTED = "POSTED"
    REVERSED = "REVERSED"


class SupplierPaymentMethod(StrEnum):
    """Supported supplier payment methods."""

    CASH = "cash"
    BANK_TRANSFER = "bank_transfer"
    CARD = "card"
    CHEQUE = "cheque"
    MOBILE_WALLET = "mobile_wallet"
    OTHER = "other"


class SupplierReturnStatus(StrEnum):
    """Lifecycle states for a supplier return."""

    DRAFT = "DRAFT"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class SupplierCreditStatus(StrEnum):
    """Credit confirmation states for a supplier return."""

    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    PARTIALLY_ACCEPTED = "PARTIALLY_ACCEPTED"
    REJECTED = "REJECTED"


class PurchaseFinancialStatus(StrEnum):
    """Derived payable status for a purchase order."""

    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"


class SupplierPayment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable supplier payment header (supports reversal, never silent deletion)."""

    __tablename__ = "supplier_payments"
    __table_args__ = (
        UniqueConstraint(
            "business_id", "payment_number", name="uq_supplier_payments_business_number"
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("status IN ('POSTED', 'REVERSED')", name="status_valid"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False, default="NPR")
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=SupplierPaymentStatus.POSTED,
        default=SupplierPaymentStatus.POSTED,
        index=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    supplier: Mapped["Supplier"] = relationship()
    allocations: Mapped[list["SupplierPaymentAllocation"]] = relationship(
        back_populates="payment",
        cascade="all, delete-orphan",
        order_by="SupplierPaymentAllocation.created_at.asc()",
    )


class SupplierPaymentAllocation(UUIDPrimaryKeyMixin, Base):
    """Allocation of a supplier payment to a specific purchase liability."""

    __tablename__ = "supplier_payment_allocations"
    __table_args__ = (
        UniqueConstraint(
            "payment_id", "purchase_id", name="uq_supplier_payment_alloc_payment_purchase"
        ),
        CheckConstraint("allocated_amount > 0", name="allocated_amount_positive"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("supplier_payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    purchase_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchases.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    payment: Mapped["SupplierPayment"] = relationship(back_populates="allocations")
    purchase: Mapped["Purchase"] = relationship()


class SupplierReturn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Supplier return header connected to a purchase order with credit tracking."""

    __tablename__ = "supplier_returns"
    __table_args__ = (
        UniqueConstraint(
            "business_id", "return_number", name="uq_supplier_returns_business_number"
        ),
        CheckConstraint("status IN ('DRAFT', 'COMPLETED', 'CANCELLED')", name="status_valid"),
        CheckConstraint(
            "credit_status IN ('NOT_APPLICABLE', 'PENDING_CONFIRMATION', "
            "'CONFIRMED', 'PARTIALLY_ACCEPTED', 'REJECTED')",
            name="credit_status_valid",
        ),
        CheckConstraint("expected_credit_amount >= 0", name="expected_credit_non_negative"),
        CheckConstraint("accepted_credit_amount >= 0", name="accepted_credit_non_negative"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purchase_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchases.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    return_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=SupplierReturnStatus.DRAFT,
        default=SupplierReturnStatus.DRAFT,
        index=True,
    )
    credit_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=SupplierCreditStatus.NOT_APPLICABLE,
        default=SupplierCreditStatus.NOT_APPLICABLE,
        index=True,
    )
    return_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    expected_credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default="0.00", default=Decimal("0.00")
    )
    accepted_credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default="0.00", default=Decimal("0.00")
    )
    credit_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    credit_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    credit_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    supplier: Mapped["Supplier"] = relationship()
    purchase: Mapped["Purchase"] = relationship()
    items: Mapped[list["SupplierReturnItem"]] = relationship(
        back_populates="supplier_return",
        cascade="all, delete-orphan",
        order_by="SupplierReturnItem.created_at.asc()",
    )


class SupplierReturnItem(UUIDPrimaryKeyMixin, Base):
    """Line item of a supplier return with preserved cost and SKU snapshots."""

    __tablename__ = "supplier_return_items"
    __table_args__ = (
        UniqueConstraint(
            "supplier_return_id",
            "purchase_item_id",
            name="uq_supplier_return_items_return_purchase_item",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_cost_snapshot >= 0", name="unit_cost_snapshot_non_negative"),
        CheckConstraint("line_credit_amount >= 0", name="line_credit_amount_non_negative"),
    )

    supplier_return_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("supplier_returns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    purchase_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_credit_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    supplier_return: Mapped["SupplierReturn"] = relationship(back_populates="items")
    purchase_item: Mapped["PurchaseItem"] = relationship()
    product: Mapped["Product"] = relationship()
