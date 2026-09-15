import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.models.business import Business
from app.models.user import User
from app.schemas.settings import BusinessSettingsResponse, BusinessSettingsUpdateRequest
from app.services import notification_service
from app.services.audit_service import record_audit_event


def _to_settings_response(business: Business, s=None) -> BusinessSettingsResponse:
    s = s or business.settings
    return BusinessSettingsResponse(
        business_id=business.id,
        business_name=business.name,
        business_email=business.email,
        business_phone=business.phone,
        business_address=business.address,
        logo_url=business.logo_url,
        tax_id=business.tax_id,
        currency_code=s.currency_code,
        currency_symbol=s.currency_symbol,
        timezone=s.timezone,
        default_tax_rate=s.default_tax_rate,
        invoice_prefix=s.invoice_prefix,
        next_invoice_seq=s.next_invoice_seq,
        default_low_stock_threshold=s.default_low_stock_threshold,
        invoice_footer_note=s.invoice_footer_note,
        updated_at=s.updated_at,
    )


async def get_business_settings(
    db: AsyncSession, business_id: uuid.UUID
) -> BusinessSettingsResponse:
    stmt = (
        select(Business).options(selectinload(Business.settings)).where(Business.id == business_id)
    )
    business = (await db.execute(stmt)).scalar_one_or_none()
    if business is None or business.settings is None:
        raise NotFoundError(
            message="Business settings not found.",
            code="SETTINGS_NOT_FOUND",
        )
    return _to_settings_response(business)


async def update_business_settings(
    db: AsyncSession,
    actor: User,
    payload: BusinessSettingsUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> BusinessSettingsResponse:
    stmt = (
        select(Business)
        .options(selectinload(Business.settings))
        .where(Business.id == actor.business_id)
    )
    business = (await db.execute(stmt)).scalar_one_or_none()
    if business is None or business.settings is None:
        raise NotFoundError(
            message="Business settings not found.",
            code="SETTINGS_NOT_FOUND",
        )

    settings_row = business.settings
    updated_fields: list[str] = []

    business_field_map = {
        "business_name": "name",
        "business_email": "email",
        "business_phone": "phone",
        "business_address": "address",
        "logo_url": "logo_url",
        "tax_id": "tax_id",
    }
    for req_field, model_field in business_field_map.items():
        value = getattr(payload, req_field)
        if value is not None:
            setattr(business, model_field, value.strip() if isinstance(value, str) else value)
            updated_fields.append(req_field)

    setting_fields = (
        "currency_code",
        "currency_symbol",
        "timezone",
        "default_tax_rate",
        "invoice_prefix",
        "default_low_stock_threshold",
        "invoice_footer_note",
    )
    for field_name in setting_fields:
        value = getattr(payload, field_name)
        if value is not None:
            setattr(settings_row, field_name, value)
            updated_fields.append(field_name)

    await record_audit_event(
        db,
        event_type="SETTINGS_UPDATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="business_settings",
        entity_id=settings_row.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"updated_fields": updated_fields},
    )
    pending_alert_emails: list[uuid.UUID] = []
    if "default_low_stock_threshold" in updated_fields and not get_settings().CELERY_ENABLED:
        _, _, pending_alert_emails = await notification_service.reconcile_business_stock_alerts(
            db, actor.business_id
        )

    await db.commit()
    await db.refresh(business)
    await db.refresh(settings_row)

    if "default_low_stock_threshold" in updated_fields:
        if get_settings().CELERY_ENABLED:
            try:
                from app.tasks.notifications import reconcile_business_alerts_task

                reconcile_business_alerts_task.delay(str(actor.business_id))
            except Exception:
                pass
        elif pending_alert_emails:
            notification_service.enqueue_pending_emails(pending_alert_emails)

    return _to_settings_response(business, settings_row)
