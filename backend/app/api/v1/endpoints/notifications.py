import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.notification import NotificationEventType
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.notification import (
    MarkAllReadResponse,
    NotificationResponse,
    ReconcileAlertsResponse,
    UnreadCountResponse,
)
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=PaginatedResponse[NotificationResponse])
async def list_notifications(
    is_read: bool | None = Query(default=None),
    event_type: NotificationEventType | None = Query(default=None),
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[NotificationResponse]:
    return await notification_service.list_notifications(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
        is_read=is_read,
        event_type=event_type,
        include_archived=include_archived,
        page=page,
        page_size=page_size,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
async def get_unread_count(
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db),
) -> UnreadCountResponse:
    count = await notification_service.get_unread_count(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
    )
    return UnreadCountResponse(unread_count=count)


@router.post("/read-all", response_model=MarkAllReadResponse)
async def mark_all_read(
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> MarkAllReadResponse:
    marked = await notification_service.mark_all_as_read(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
    )
    return MarkAllReadResponse(marked_count=marked)


@router.post("/reconcile", response_model=ReconcileAlertsResponse)
async def reconcile_alerts(
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> ReconcileAlertsResponse:
    scanned, created, pending_ids = await notification_service.reconcile_business_stock_alerts(
        db, current_user.business_id
    )
    await db.commit()
    notification_service.enqueue_pending_emails(pending_ids)
    return ReconcileAlertsResponse(scanned_count=scanned, notifications_created=created)


@router.get("/{notification_id}", response_model=NotificationResponse)
async def get_notification(
    notification_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    notif = await notification_service.get_notification(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
        notification_id=notification_id,
    )
    return NotificationResponse.model_validate(notif)


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    return await notification_service.mark_as_read(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
        notification_id=notification_id,
    )


@router.delete("/{notification_id}", response_model=NotificationResponse)
async def archive_notification(
    notification_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    return await notification_service.archive_notification(
        db,
        business_id=current_user.business_id,
        recipient_id=current_user.id,
        notification_id=notification_id,
    )
