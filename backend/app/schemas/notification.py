import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.notification import EmailDeliveryStatus, NotificationEventType


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    recipient_id: uuid.UUID
    product_id: uuid.UUID | None = None
    event_type: NotificationEventType
    title: str
    message: str
    product_name_snapshot: str | None = None
    sku_snapshot: str | None = None
    previous_stock: int | None = None
    new_stock: int | None = None
    threshold_snapshot: int | None = None
    is_read: bool
    read_at: datetime | None = None
    is_archived: bool
    archived_at: datetime | None = None
    email_status: EmailDeliveryStatus
    created_at: datetime


class UnreadCountResponse(BaseModel):
    unread_count: int


class MarkAllReadResponse(BaseModel):
    marked_count: int


class ReconcileAlertsResponse(BaseModel):
    scanned_count: int
    notifications_created: int
