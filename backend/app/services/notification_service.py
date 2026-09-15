import logging
import math
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, event, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.rbac import RoleName
from app.models.business import Business
from app.models.notification import (
    EmailDeliveryStatus,
    Notification,
    NotificationEmailOutbox,
    NotificationEventType,
    OutboxStatus,
    ProductAlertState,
    StockCondition,
)
from app.models.product import Product
from app.models.user import Role, User
from app.schemas.common import PaginatedResponse
from app.schemas.notification import NotificationResponse
from app.services.email_service import send_email_sync

logger = logging.getLogger(__name__)


def compute_stock_condition(stock: int, threshold: int) -> StockCondition:
    """Classify integer stock against the product's reorder threshold."""
    if stock <= 0:
        return StockCondition.OUT_OF_STOCK
    if stock <= threshold:
        return StockCondition.LOW_STOCK
    return StockCondition.NORMAL


def _build_alert_copy(
    product: Product,
    event_type: NotificationEventType,
    prev_qty: int,
    new_qty: int,
    threshold: int,
) -> tuple[str, str]:
    if event_type == NotificationEventType.OUT_OF_STOCK:
        return (
            f"Out of stock: {product.name}",
            (
                f"{product.name} ({product.sku}) is now out of stock "
                f"(0 {product.unit}, down from {prev_qty}; threshold: {threshold})."
            ),
        )
    if event_type == NotificationEventType.LOW_STOCK:
        return (
            f"Low stock alert: {product.name}",
            (
                f"{product.name} ({product.sku}) reached {new_qty} {product.unit} "
                f"(previous: {prev_qty}, threshold: {threshold})."
            ),
        )
    return (
        f"Stock recovered: {product.name}",
        (
            f"{product.name} ({product.sku}) recovered to {new_qty} {product.unit} "
            f"(above threshold: {threshold})."
        ),
    )


async def _persist_notifications_with_outbox(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipients: list[User],
    product: Product,
    event_type: NotificationEventType,
    prev_qty: int,
    new_qty: int,
    threshold: int,
    event_key: str,
    requires_email: bool,
) -> tuple[int, list[uuid.UUID]]:
    """Persist per-recipient Notification and transactional outbox rows atomically."""
    title, message = _build_alert_copy(product, event_type, prev_qty, new_qty, threshold)
    created = 0
    pending_email_ids: list[uuid.UUID] = []

    for recipient in recipients:
        email_status = (
            str(EmailDeliveryStatus.PENDING)
            if requires_email and recipient.email
            else str(EmailDeliveryStatus.NOT_REQUIRED)
        )
        notif = Notification(
            business_id=business_id,
            recipient_id=recipient.id,
            product_id=product.id,
            event_type=str(event_type),
            title=title,
            message=message,
            product_name_snapshot=product.name,
            sku_snapshot=product.sku,
            previous_stock=prev_qty,
            new_stock=new_qty,
            threshold_snapshot=threshold,
            dedupe_key=event_key,
            email_status=email_status,
        )
        db.add(notif)
        await db.flush()
        created += 1

        if email_status == str(EmailDeliveryStatus.PENDING):
            db.add(
                NotificationEmailOutbox(
                    business_id=business_id,
                    notification_id=notif.id,
                    status=str(OutboxStatus.PENDING),
                )
            )
            pending_email_ids.append(notif.id)

    return created, pending_email_ids


async def _get_alert_recipients(db: AsyncSession, business_id: uuid.UUID) -> list[User]:
    stmt = (
        select(User)
        .join(Role, User.role_id == Role.id)
        .where(
            User.business_id == business_id,
            User.is_active.is_(True),
            Role.name.in_([str(RoleName.ADMIN), str(RoleName.MANAGER)]),
        )
        .order_by(User.id.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def evaluate_stock_transitions(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    transitions: list[tuple[Product, int, int]],
) -> list[uuid.UUID]:
    """Evaluate stock condition transitions inside the active transaction.

    Persists ProductAlertState and Notification rows atomically. Returns notification IDs
    queued for post-commit email delivery.
    """
    if not transitions:
        return []

    settings = get_settings()
    recipients = await _get_alert_recipients(db, business_id)
    pending_email_ids: list[uuid.UUID] = []

    for product, prev_qty, new_qty in transitions:
        if product.status != "active":
            continue

        threshold = product.min_stock_threshold
        state = (
            await db.execute(
                select(ProductAlertState)
                .where(ProductAlertState.product_id == product.id)
                .with_for_update()
            )
        ).scalar_one_or_none()

        prev_condition = (
            StockCondition(state.condition)
            if state is not None
            else compute_stock_condition(prev_qty, threshold)
        )
        new_condition = compute_stock_condition(new_qty, threshold)

        if state is None:
            state = ProductAlertState(
                product_id=product.id,
                business_id=business_id,
                condition=str(new_condition),
                last_threshold=threshold,
            )
            db.add(state)
            if new_condition == StockCondition.NORMAL:
                continue

        if prev_condition == new_condition:
            state.last_threshold = threshold
            continue

        if new_condition == StockCondition.OUT_OF_STOCK:
            event_type = NotificationEventType.OUT_OF_STOCK
        elif new_condition == StockCondition.LOW_STOCK:
            event_type = NotificationEventType.LOW_STOCK
        else:
            event_type = NotificationEventType.STOCK_RECOVERED

        event_key = f"{product.id}:{event_type}:{uuid.uuid4().hex[:12]}"
        state.condition = str(new_condition)
        state.last_threshold = threshold
        state.last_event_key = event_key

        if not recipients:
            continue

        requires_email = settings.SMTP_ENABLED and event_type in {
            NotificationEventType.LOW_STOCK,
            NotificationEventType.OUT_OF_STOCK,
        }
        _, created_pending_ids = await _persist_notifications_with_outbox(
            db,
            business_id=business_id,
            recipients=recipients,
            product=product,
            event_type=event_type,
            prev_qty=prev_qty,
            new_qty=new_qty,
            threshold=threshold,
            event_key=event_key,
            requires_email=requires_email,
        )
        pending_email_ids.extend(created_pending_ids)

    return pending_email_ids


async def reconcile_business_stock_alerts(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    batch_size: int = 200,
) -> tuple[int, int, list[uuid.UUID]]:
    """Reconcile active products against their thresholds without duplicating active alerts."""
    settings = get_settings()
    recipients = await _get_alert_recipients(db, business_id)
    scanned_count = 0
    created_count = 0
    pending_email_ids: list[uuid.UUID] = []
    offset = 0

    while True:
        products = list(
            (
                await db.execute(
                    select(Product)
                    .where(Product.business_id == business_id, Product.status == "active")
                    .order_by(Product.id.asc())
                    .offset(offset)
                    .limit(batch_size)
                )
            )
            .scalars()
            .all()
        )
        if not products:
            break

        for product in products:
            scanned_count += 1
            threshold = product.min_stock_threshold
            new_condition = compute_stock_condition(product.current_stock, threshold)

            state = (
                await db.execute(
                    select(ProductAlertState)
                    .where(ProductAlertState.product_id == product.id)
                    .with_for_update()
                )
            ).scalar_one_or_none()

            if state is None:
                state = ProductAlertState(
                    product_id=product.id,
                    business_id=business_id,
                    condition=str(new_condition),
                    last_threshold=threshold,
                )
                db.add(state)
                if new_condition == StockCondition.NORMAL:
                    continue
                event_type = (
                    NotificationEventType.OUT_OF_STOCK
                    if new_condition == StockCondition.OUT_OF_STOCK
                    else NotificationEventType.LOW_STOCK
                )
                prev_qty = product.current_stock
            else:
                prev_condition = StockCondition(state.condition)
                if prev_condition == new_condition:
                    state.last_threshold = threshold
                    continue
                state.condition = str(new_condition)
                state.last_threshold = threshold
                if new_condition == StockCondition.OUT_OF_STOCK:
                    event_type = NotificationEventType.OUT_OF_STOCK
                elif new_condition == StockCondition.LOW_STOCK:
                    event_type = NotificationEventType.LOW_STOCK
                else:
                    event_type = NotificationEventType.STOCK_RECOVERED
                prev_qty = product.current_stock

            event_key = f"{product.id}:reconcile:{event_type}:{uuid.uuid4().hex[:12]}"
            state.last_event_key = event_key

            if not recipients:
                continue

            requires_email = settings.SMTP_ENABLED and event_type in {
                NotificationEventType.LOW_STOCK,
                NotificationEventType.OUT_OF_STOCK,
            }
            created_for_product, created_pending_ids = await _persist_notifications_with_outbox(
                db,
                business_id=business_id,
                recipients=recipients,
                product=product,
                event_type=event_type,
                prev_qty=prev_qty,
                new_qty=product.current_stock,
                threshold=threshold,
                event_key=event_key,
                requires_email=requires_email,
            )
            created_count += created_for_product
            pending_email_ids.extend(created_pending_ids)

        offset += len(products)

    return scanned_count, created_count, pending_email_ids


async def deliver_notification_email(db: AsyncSession, notification_id: uuid.UUID) -> None:
    """Idempotently deliver an alert email for a persisted Notification + Outbox record."""
    settings = get_settings()
    if not settings.SMTP_ENABLED:
        return

    notif = (
        await db.execute(
            select(Notification).where(Notification.id == notification_id).with_for_update()
        )
    ).scalar_one_or_none()
    if notif is None or notif.email_status == str(EmailDeliveryStatus.SENT):
        return

    outbox = (
        await db.execute(
            select(NotificationEmailOutbox)
            .where(NotificationEmailOutbox.notification_id == notification_id)
            .with_for_update()
        )
    ).scalar_one_or_none()

    if outbox is not None:
        if outbox.status == str(OutboxStatus.SENT):
            notif.email_status = str(EmailDeliveryStatus.SENT)
            await db.commit()
            return
        if outbox.status == str(OutboxStatus.FAILED):
            return
        outbox.status = str(OutboxStatus.PROCESSING)
        outbox.locked_at = datetime.now(UTC)
        outbox.attempts += 1

    recipient = (
        await db.execute(select(User).where(User.id == notif.recipient_id))
    ).scalar_one_or_none()
    business = (
        await db.execute(select(Business).where(Business.id == notif.business_id))
    ).scalar_one_or_none()
    if recipient is None or not recipient.email or not recipient.is_active:
        notif.email_status = str(EmailDeliveryStatus.NOT_REQUIRED)
        if outbox is not None:
            outbox.status = str(OutboxStatus.SENT)
            outbox.locked_at = None
            outbox.sent_at = datetime.now(UTC)
        await db.commit()
        return

    biz_name = business.name if business else settings.APP_NAME
    inventory_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/inventory"
    subject = f"[{biz_name}] {notif.title}"
    body_text = (
        f"Hello {recipient.full_name},\n\n"
        f"{notif.message}\n\n"
        f"Event: {notif.event_type}\n"
        f"Product: {notif.product_name_snapshot or 'N/A'} ({notif.sku_snapshot or 'N/A'})\n"
        f"Previous Stock: {notif.previous_stock}\n"
        f"Current Stock: {notif.new_stock}\n"
        f"Threshold: {notif.threshold_snapshot}\n\n"
        f"Review inventory: {inventory_url}\n"
    )

    try:
        send_email_sync(recipient=recipient.email, subject=subject, body_text=body_text)
        now_utc = datetime.now(UTC)
        notif.email_status = str(EmailDeliveryStatus.SENT)
        notif.email_sent_at = now_utc
        notif.email_error = None
        if outbox is not None:
            outbox.status = str(OutboxStatus.SENT)
            outbox.sent_at = now_utc
            outbox.locked_at = None
            outbox.last_error = None
        await db.commit()
    except Exception as exc:
        err_name = type(exc).__name__[:255]
        notif.email_error = err_name
        if outbox is not None:
            outbox.locked_at = None
            outbox.last_error = err_name
            if outbox.attempts >= outbox.max_attempts:
                outbox.status = str(OutboxStatus.FAILED)
                notif.email_status = str(EmailDeliveryStatus.FAILED)
            else:
                backoff_seconds = min(300, 15 * (2 ** max(0, outbox.attempts - 1)))
                outbox.status = str(OutboxStatus.PENDING)
                outbox.next_attempt_at = datetime.now(UTC) + timedelta(seconds=backoff_seconds)
                notif.email_status = str(EmailDeliveryStatus.PENDING)
        else:
            notif.email_status = str(EmailDeliveryStatus.FAILED)
        await db.commit()
        raise


def enqueue_pending_emails(notification_ids: list[uuid.UUID]) -> bool:
    """Enqueue pending alert emails after transaction commit without failing stock ops."""
    if not notification_ids:
        return True
    settings = get_settings()
    if not settings.SMTP_ENABLED or not settings.CELERY_ENABLED:
        return False

    try:
        from app.tasks.notifications import send_notification_email_task

        for nid in notification_ids:
            send_notification_email_task.delay(str(nid))
        return True
    except Exception as exc:
        logger.warning(
            "Failed to enqueue %d notification email task(s): %s",
            len(notification_ids),
            type(exc).__name__,
        )
        return False


async def recover_pending_email_outbox(
    db: AsyncSession,
    *,
    batch_size: int = 50,
    dispatch_via_celery: bool = True,
    stale_lock_seconds: int = 300,
) -> dict[str, int]:
    """Claim due outbox events with SKIP LOCKED and dispatch or deliver them safely."""
    settings = get_settings()
    if not settings.SMTP_ENABLED:
        return {"claimed": 0, "dispatched": 0, "delivered": 0, "failed": 0}

    now_utc = datetime.now(UTC)
    stale_before = now_utc - timedelta(seconds=stale_lock_seconds)

    rows = list(
        (
            await db.execute(
                select(NotificationEmailOutbox)
                .where(
                    or_(
                        and_(
                            NotificationEmailOutbox.status == str(OutboxStatus.PENDING),
                            NotificationEmailOutbox.next_attempt_at <= now_utc,
                        ),
                        and_(
                            NotificationEmailOutbox.status == str(OutboxStatus.PROCESSING),
                            or_(
                                NotificationEmailOutbox.locked_at.is_(None),
                                NotificationEmailOutbox.locked_at <= stale_before,
                            ),
                        ),
                    )
                )
                .order_by(NotificationEmailOutbox.next_attempt_at.asc())
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return {"claimed": 0, "dispatched": 0, "delivered": 0, "failed": 0}

    notification_ids = [row.notification_id for row in rows]
    for row in rows:
        row.status = str(OutboxStatus.PROCESSING)
        row.locked_at = now_utc
    await db.commit()

    if dispatch_via_celery and settings.CELERY_ENABLED:
        if enqueue_pending_emails(notification_ids):
            return {
                "claimed": len(rows),
                "dispatched": len(rows),
                "delivered": 0,
                "failed": 0,
            }
        # Broker unavailable: release lock back to PENDING for the next sweep
        await db.execute(
            update(NotificationEmailOutbox)
            .where(NotificationEmailOutbox.notification_id.in_(notification_ids))
            .values(status=str(OutboxStatus.PENDING), locked_at=None)
        )
        await db.commit()
        return {"claimed": len(rows), "dispatched": 0, "delivered": 0, "failed": len(rows)}

    delivered = 0
    failed = 0
    for nid in notification_ids:
        try:
            await deliver_notification_email(db, nid)
            delivered += 1
        except Exception:
            failed += 1
    return {
        "claimed": len(rows),
        "dispatched": 0,
        "delivered": delivered,
        "failed": failed,
    }


async def queue_stock_transitions(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    transitions: list[tuple[Product, int, int]],
) -> list[uuid.UUID]:
    """Evaluate stock transitions in-transaction and buffer email IDs for post-commit."""
    pending_ids = await evaluate_stock_transitions(
        db,
        business_id=business_id,
        transitions=transitions,
    )
    if pending_ids:
        bucket = db.info.setdefault("_pending_notification_email_ids", [])
        bucket.extend(pending_ids)
    return pending_ids


@event.listens_for(Session, "after_commit")
def _dispatch_notifications_after_commit(session: Session) -> None:
    pending_ids = session.info.pop("_pending_notification_email_ids", None)
    if pending_ids:
        enqueue_pending_emails(pending_ids)


@event.listens_for(Session, "after_rollback")
def _clear_notifications_after_rollback(session: Session) -> None:
    session.info.pop("_pending_notification_email_ids", None)


async def list_notifications(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
    is_read: bool | None = None,
    event_type: NotificationEventType | None = None,
    include_archived: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[NotificationResponse]:
    filters = [
        Notification.business_id == business_id,
        Notification.recipient_id == recipient_id,
    ]
    if not include_archived:
        filters.append(Notification.is_archived.is_(False))
    if is_read is not None:
        filters.append(Notification.is_read.is_(is_read))
    if event_type is not None:
        filters.append(Notification.event_type == str(event_type))

    total = int(
        (await db.execute(select(func.count(Notification.id)).where(*filters))).scalar_one()
    )
    total_pages = max(1, math.ceil(total / page_size))

    rows = (
        (
            await db.execute(
                select(Notification)
                .where(*filters)
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return PaginatedResponse[NotificationResponse](
        items=[NotificationResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_unread_count(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
) -> int:
    return int(
        (
            await db.execute(
                select(func.count(Notification.id)).where(
                    Notification.business_id == business_id,
                    Notification.recipient_id == recipient_id,
                    Notification.is_archived.is_(False),
                    Notification.is_read.is_(False),
                )
            )
        ).scalar_one()
    )


async def get_notification(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
    notification_id: uuid.UUID,
) -> Notification:
    notif = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.business_id == business_id,
                Notification.recipient_id == recipient_id,
            )
        )
    ).scalar_one_or_none()
    if notif is None:
        raise NotFoundError(message="Notification not found.", code="NOTIFICATION_NOT_FOUND")
    return notif


async def mark_as_read(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
    notification_id: uuid.UUID,
) -> NotificationResponse:
    notif = await get_notification(
        db,
        business_id=business_id,
        recipient_id=recipient_id,
        notification_id=notification_id,
    )
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(notif)
    return NotificationResponse.model_validate(notif)


async def mark_all_as_read(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
) -> int:
    now_utc = datetime.now(UTC)
    result = await db.execute(
        update(Notification)
        .where(
            Notification.business_id == business_id,
            Notification.recipient_id == recipient_id,
            Notification.is_archived.is_(False),
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now_utc)
    )
    await db.commit()
    return int(result.rowcount or 0)


async def archive_notification(
    db: AsyncSession,
    *,
    business_id: uuid.UUID,
    recipient_id: uuid.UUID,
    notification_id: uuid.UUID,
) -> NotificationResponse:
    notif = await get_notification(
        db,
        business_id=business_id,
        recipient_id=recipient_id,
        notification_id=notification_id,
    )
    if not notif.is_archived:
        notif.is_archived = True
        notif.archived_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(notif)
    return NotificationResponse.model_validate(notif)
