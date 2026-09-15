import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class StockCondition(StrEnum):
    """Inventory stock condition states for transition-based alerting."""

    NORMAL = "NORMAL"
    LOW_STOCK = "LOW_STOCK"
    OUT_OF_STOCK = "OUT_OF_STOCK"


class NotificationEventType(StrEnum):
    """Supported notification event categories."""

    LOW_STOCK = "LOW_STOCK"
    OUT_OF_STOCK = "OUT_OF_STOCK"
    STOCK_RECOVERED = "STOCK_RECOVERED"
    SYSTEM = "SYSTEM"


class EmailDeliveryStatus(StrEnum):
    """Delivery state for outbound alert emails."""

    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"


class ProductAlertState(Base):
    """Tracks the current stock-alert condition per product to prevent duplicate alerts."""

    __tablename__ = "product_alert_states"
    __table_args__ = (
        CheckConstraint(
            "condition IN ('NORMAL', 'LOW_STOCK', 'OUT_OF_STOCK')",
            name="condition_valid",
        ),
        CheckConstraint("last_threshold >= 0", name="last_threshold_non_negative"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    condition: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="NORMAL", default="NORMAL"
    )
    last_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    last_event_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Notification(UUIDPrimaryKeyMixin, Base):
    """Business- and user-scoped operational notification with email outbox status."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('LOW_STOCK', 'OUT_OF_STOCK', 'STOCK_RECOVERED', 'SYSTEM')",
            name="event_type_valid",
        ),
        CheckConstraint(
            "email_status IN ('NOT_REQUIRED', 'PENDING', 'SENT', 'FAILED')",
            name="email_status_valid",
        ),
        Index(
            "uq_notifications_recipient_dedupe_key",
            "recipient_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
        Index(
            "ix_notifications_recipient_unread",
            "business_id",
            "recipient_id",
            "is_archived",
            "is_read",
            "created_at",
        ),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    product_name_snapshot: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sku_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    threshold_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(160), nullable=True)

    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    email_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="NOT_REQUIRED", default="NOT_REQUIRED"
    )
    email_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )


class OutboxStatus(StrEnum):
    """Transactional outbox dispatch lifecycle states."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SENT = "SENT"
    FAILED = "FAILED"


class NotificationEmailOutbox(UUIDPrimaryKeyMixin, Base):
    """Transactional outbox for durable asynchronous notification email delivery."""

    __tablename__ = "notification_email_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SENT', 'FAILED')",
            name="outbox_status_valid",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        Index(
            "ix_notification_email_outbox_poll",
            "status",
            "next_attempt_at",
        ),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    notification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("notifications.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING", default="PENDING"
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", default=0)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="5", default=5
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
