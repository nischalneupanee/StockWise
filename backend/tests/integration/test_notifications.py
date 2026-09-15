import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.business import Business, BusinessSetting
from app.models.notification import (
    EmailDeliveryStatus,
    Notification,
    NotificationEmailOutbox,
    OutboxStatus,
)
from app.models.user import Role, User
from app.services.notification_service import (
    deliver_notification_email,
    recover_pending_email_outbox,
)


async def _setup_business_with_users(client: AsyncClient) -> dict[str, dict[str, str]]:
    reg = await client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Alert Test Store",
            "business_email": "alerts@store.np",
            "admin_full_name": "Admin Alert",
            "admin_email": "admin@store.np",
            "password": "AdminPassword123!",
            "password_confirmation": "AdminPassword123!",
        },
    )
    assert reg.status_code == 201
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@store.np", "password": "AdminPassword123!"},
    )
    admin_hdrs = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    # Create Manager and Staff
    assert (
        await client.post(
            "/api/v1/employees",
            headers=admin_hdrs,
            json={
                "full_name": "Manager User",
                "email": "manager@store.np",
                "password": "ManagerPassword123!",
                "role": "manager",
            },
        )
    ).status_code == 201
    mgr_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "manager@store.np", "password": "ManagerPassword123!"},
    )
    mgr_hdrs = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    assert (
        await client.post(
            "/api/v1/employees",
            headers=admin_hdrs,
            json={
                "full_name": "Staff User",
                "email": "staff@store.np",
                "password": "StaffPassword123!",
                "role": "staff",
            },
        )
    ).status_code == 201
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@store.np", "password": "StaffPassword123!"},
    )
    staff_hdrs = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

    return {"admin": admin_hdrs, "manager": mgr_hdrs, "staff": staff_hdrs}


@pytest.mark.asyncio
async def test_stock_transition_notifications_dedupe_recovery_and_rbac(
    client: AsyncClient,
) -> None:
    users = await _setup_business_with_users(client)
    admin_h = users["admin"]
    mgr_h = users["manager"]
    staff_h = users["staff"]

    # Staff is forbidden from notification endpoints
    assert (await client.get("/api/v1/notifications", headers=staff_h)).status_code == 403
    assert (
        await client.get("/api/v1/notifications/unread-count", headers=staff_h)
    ).status_code == 403
    assert (await client.post("/api/v1/notifications/read-all", headers=staff_h)).status_code == 403

    # Create product with stock=20, threshold=10 (NORMAL -> no alert)
    prod = await client.post(
        "/api/v1/products",
        headers=admin_h,
        json={
            "name": "Alert Kettle",
            "sku": "ALERT-001",
            "purchase_price": "500.00",
            "selling_price": "900.00",
            "opening_stock": 20,
            "min_stock_threshold": 10,
            "unit": "pcs",
        },
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]
    assert (await client.get("/api/v1/notifications/unread-count", headers=admin_h)).json()[
        "unread_count"
    ] == 0

    # 20 -> 15 (still NORMAL -> no alert)
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "product_id": prod_id,
                "mode": "DECREASE",
                "quantity": 5,
                "reason": "Normal sale/check",
            },
        )
    ).status_code == 200
    assert (await client.get("/api/v1/notifications/unread-count", headers=admin_h)).json()[
        "unread_count"
    ] == 0

    # 15 -> 10 (NORMAL -> LOW_STOCK: creates 1 alert for admin, 1 for manager)
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "product_id": prod_id,
                "mode": "DECREASE",
                "quantity": 5,
                "reason": "Crossed threshold",
            },
        )
    ).status_code == 200
    admin_list = (await client.get("/api/v1/notifications", headers=admin_h)).json()
    mgr_list = (await client.get("/api/v1/notifications", headers=mgr_h)).json()
    assert admin_list["total"] == 1
    assert mgr_list["total"] == 1
    assert admin_list["items"][0]["event_type"] == "LOW_STOCK"

    # Admin cannot read or mutate Manager's notification (user ownership isolation)
    mgr_notif_id = mgr_list["items"][0]["id"]
    assert (
        await client.get(f"/api/v1/notifications/{mgr_notif_id}", headers=admin_h)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/notifications/{mgr_notif_id}/read", headers=admin_h)
    ).status_code == 404

    # 10 -> 5 (stays LOW_STOCK -> NO duplicate alert)
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "product_id": prod_id,
                "mode": "DECREASE",
                "quantity": 5,
                "reason": "Still low",
            },
        )
    ).status_code == 200
    assert (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"] == 1

    # 5 -> 0 via Sale checkout (LOW_STOCK -> OUT_OF_STOCK)
    draft = await client.post(
        "/api/v1/sales",
        headers=admin_h,
        json={"items": [{"product_id": prod_id, "quantity": 5}]},
    )
    assert draft.status_code == 201
    sale_id = draft.json()["id"]
    assert (
        await client.post(
            f"/api/v1/sales/{sale_id}/complete",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={},
        )
    ).status_code == 200

    after_sale = (await client.get("/api/v1/notifications", headers=admin_h)).json()
    assert after_sale["total"] == 2
    assert any(
        item["event_type"] == "OUT_OF_STOCK" and item["new_stock"] == 0
        for item in after_sale["items"]
    )

    # Cancel sale restores 5 units (0 -> 5: OUT_OF_STOCK -> LOW_STOCK)
    assert (
        await client.post(
            f"/api/v1/sales/{sale_id}/cancel",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={"reason": "Customer cancelled"},
        )
    ).status_code == 200
    after_cancel = (await client.get("/api/v1/notifications", headers=admin_h)).json()
    assert after_cancel["total"] == 3
    assert any(
        item["event_type"] == "LOW_STOCK" and item["new_stock"] == 5
        for item in after_cancel["items"]
    )

    # Replenish 5 -> 15 (LOW_STOCK -> NORMAL: STOCK_RECOVERED)
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "product_id": prod_id,
                "mode": "INCREASE",
                "quantity": 10,
                "reason": "Restocked",
            },
        )
    ).status_code == 200
    after_recover = (await client.get("/api/v1/notifications", headers=admin_h)).json()
    assert after_recover["total"] == 4
    assert any(
        item["event_type"] == "STOCK_RECOVERED" and item["new_stock"] == 15
        for item in after_recover["items"]
    )

    # Drop again 15 -> 8 -> new LOW_STOCK alert after genuine recovery!
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "product_id": prod_id,
                "mode": "DECREASE",
                "quantity": 7,
                "reason": "Second drop",
            },
        )
    ).status_code == 200
    after_second_drop = (await client.get("/api/v1/notifications", headers=admin_h)).json()
    assert after_second_drop["total"] == 5
    assert (
        sum(
            1
            for item in after_second_drop["items"]
            if item["event_type"] == "LOW_STOCK" and item["new_stock"] == 8
        )
        == 1
    )

    # Test read-state, filter, mark-all-read, and archive
    first_id = after_second_drop["items"][0]["id"]
    mark_one = await client.post(f"/api/v1/notifications/{first_id}/read", headers=admin_h)
    assert mark_one.status_code == 200
    assert mark_one.json()["is_read"] is True
    assert (await client.get("/api/v1/notifications/unread-count", headers=admin_h)).json()[
        "unread_count"
    ] == 4

    mark_all = await client.post("/api/v1/notifications/read-all", headers=admin_h)
    assert mark_all.status_code == 200
    assert mark_all.json()["marked_count"] == 4
    assert (await client.get("/api/v1/notifications/unread-count", headers=admin_h)).json()[
        "unread_count"
    ] == 0

    arch = await client.delete(f"/api/v1/notifications/{first_id}", headers=admin_h)
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True
    assert (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"] == 4


@pytest.mark.asyncio
async def test_threshold_reconciliation_and_email_delivery_idempotency(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    users = await _setup_business_with_users(client)
    admin_h = users["admin"]

    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_USE_TLS", "false")
    monkeypatch.setenv("CELERY_ENABLED", "false")
    get_settings.cache_clear()

    try:
        # Create product at stock=12, threshold=5 (NORMAL)
        prod = await client.post(
            "/api/v1/products",
            headers=admin_h,
            json={
                "name": "Reconcile Lamp",
                "sku": "REC-LAMP",
                "purchase_price": "300.00",
                "selling_price": "600.00",
                "opening_stock": 12,
                "min_stock_threshold": 5,
                "unit": "pcs",
            },
        )
        assert prod.status_code == 201
        prod_id = prod.json()["id"]

        # Raising product's min_stock_threshold to 15 triggers LOW_STOCK transition!
        upd = await client.patch(
            f"/api/v1/products/{prod_id}",
            headers=admin_h,
            json={"min_stock_threshold": 15},
        )
        assert upd.status_code == 200

        # Reconcile again must NOT duplicate alerts
        rec = await client.post("/api/v1/notifications/reconcile", headers=admin_h)
        assert rec.status_code == 200
        assert rec.json()["notifications_created"] == 0

        notif = (
            await db_session.execute(
                select(Notification).where(Notification.product_id == uuid.UUID(prod_id)).limit(1)
            )
        ).scalar_one()
        assert notif.email_status == str(EmailDeliveryStatus.PENDING)

        # Deliver email with mocked SMTP -> SENT, and second call is idempotent (1 send)
        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__.return_value = smtp_instance
        smtp_cm.__exit__.return_value = False

        with patch("app.services.email_service.smtplib.SMTP", return_value=smtp_cm):
            await deliver_notification_email(db_session, notif.id)
            await deliver_notification_email(db_session, notif.id)
            smtp_instance.send_message.assert_called_once()

        await db_session.refresh(notif)
        assert notif.email_status == str(EmailDeliveryStatus.SENT)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_outbox_recovery_transient_and_permanent_smtp_failures(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    users = await _setup_business_with_users(client)
    admin_h = users["admin"]
    mgr_h = users["manager"]

    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_USE_TLS", "false")
    monkeypatch.setenv("CELERY_ENABLED", "true")
    get_settings.cache_clear()

    try:
        # Create product at stock=10, threshold=5 (NORMAL)
        prod = await client.post(
            "/api/v1/products",
            headers=admin_h,
            json={
                "name": "Outbox Kettle",
                "sku": "OUTBOX-001",
                "purchase_price": "200.00",
                "selling_price": "400.00",
                "opening_stock": 10,
                "min_stock_threshold": 5,
                "unit": "pcs",
            },
        )
        assert prod.status_code == 201
        prod_id = prod.json()["id"]

        # 1. Broker dispatch fails after DB commit -> Notification + Outbox persisted cleanly
        with patch(
            "app.tasks.notifications.send_notification_email_task.delay",
            side_effect=ConnectionError("Redis unavailable"),
        ):
            adj = await client.post(
                "/api/v1/inventory/adjustments",
                headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
                json={
                    "product_id": prod_id,
                    "mode": "DECREASE",
                    "quantity": 6,
                    "reason": "Broker outage test",
                },
            )
            assert adj.status_code == 200

        # Both admin and manager still see the in-app notification
        assert (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"] == 1
        assert (await client.get("/api/v1/notifications", headers=mgr_h)).json()["total"] == 1

        outbox_rows = list(
            (
                await db_session.execute(
                    select(NotificationEmailOutbox).order_by(
                        NotificationEmailOutbox.created_at.asc()
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(outbox_rows) == 2
        assert all(row.status == str(OutboxStatus.PENDING) for row in outbox_rows)

        # 2. Simulate worker restart leaving a stale PROCESSING lock on row 0
        outbox_rows[0].status = str(OutboxStatus.PROCESSING)
        outbox_rows[0].locked_at = datetime.now(UTC) - timedelta(minutes=10)
        await db_session.commit()

        # 3. Transient SMTP failure -> increments attempts, schedules backoff, stays PENDING
        with patch(
            "app.services.email_service.smtplib.SMTP",
            side_effect=smtplib.SMTPServerDisconnected("Temporary SMTP error"),
        ):
            res_fail = await recover_pending_email_outbox(db_session, dispatch_via_celery=False)
        assert res_fail["claimed"] == 2
        assert res_fail["failed"] == 2

        for row in outbox_rows:
            await db_session.refresh(row)
            assert row.status == str(OutboxStatus.PENDING)
            assert row.attempts == 1
            assert row.last_error == "SMTPServerDisconnected"
            assert row.next_attempt_at > datetime.now(UTC)

        # 4. Advance next_attempt_at and succeed -> SENT once, duplicate run sends 0
        for row in outbox_rows:
            row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        await db_session.commit()

        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__.return_value = smtp_instance
        smtp_cm.__exit__.return_value = False
        with patch("app.services.email_service.smtplib.SMTP", return_value=smtp_cm):
            res_ok = await recover_pending_email_outbox(db_session, dispatch_via_celery=False)
            res_dup = await recover_pending_email_outbox(db_session, dispatch_via_celery=False)
            await deliver_notification_email(db_session, outbox_rows[0].notification_id)
        assert res_ok["delivered"] == 2
        assert res_dup["claimed"] == 0
        assert smtp_instance.send_message.call_count == 2

        for row in outbox_rows:
            await db_session.refresh(row)
            assert row.status == str(OutboxStatus.SENT)
            notif = (
                await db_session.execute(
                    select(Notification).where(Notification.id == row.notification_id)
                )
            ).scalar_one()
            assert notif.email_status == str(EmailDeliveryStatus.SENT)

        # 5. Permanent SMTP failure after max_attempts -> FAILED, in-app remains visible
        with patch("app.tasks.notifications.send_notification_email_task.delay"):
            adj2 = await client.post(
                "/api/v1/inventory/adjustments",
                headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
                json={
                    "product_id": prod_id,
                    "mode": "SET",
                    "quantity": 0,
                    "reason": "Permanent failure test",
                },
            )
            assert adj2.status_code == 200

        new_outbox = (
            await db_session.execute(
                select(NotificationEmailOutbox)
                .where(NotificationEmailOutbox.status == str(OutboxStatus.PENDING))
                .limit(1)
            )
        ).scalar_one()
        new_outbox.max_attempts = 2
        await db_session.commit()

        with patch(
            "app.services.email_service.smtplib.SMTP",
            side_effect=smtplib.SMTPException("Permanent rejection"),
        ):
            with pytest.raises(smtplib.SMTPException):
                await deliver_notification_email(db_session, new_outbox.notification_id)
            await db_session.refresh(new_outbox)
            assert new_outbox.status == str(OutboxStatus.PENDING)
            with pytest.raises(smtplib.SMTPException):
                await deliver_notification_email(db_session, new_outbox.notification_id)

        await db_session.refresh(new_outbox)
        assert new_outbox.status == str(OutboxStatus.FAILED)
        perm_notif = (
            await db_session.execute(
                select(Notification).where(Notification.id == new_outbox.notification_id)
            )
        ).scalar_one()
        assert perm_notif.email_status == str(EmailDeliveryStatus.FAILED)
        assert (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"] == 2
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_threshold_default_inheritance_and_archived_product_exclusion(
    client: AsyncClient,
) -> None:
    users = await _setup_business_with_users(client)
    admin_h = users["admin"]

    # Update business default_low_stock_threshold to 7
    upd_settings = await client.patch(
        "/api/v1/settings",
        headers=admin_h,
        json={"default_low_stock_threshold": 7},
    )
    assert upd_settings.status_code == 200

    # Product without explicit min_stock_threshold inherits business default (7)
    p_default = await client.post(
        "/api/v1/products",
        headers=admin_h,
        json={
            "name": "Inherited Threshold Item",
            "sku": "INH-001",
            "purchase_price": "100.00",
            "selling_price": "150.00",
            "opening_stock": 10,
            "unit": "pcs",
        },
    )
    assert p_default.status_code == 201
    assert p_default.json()["min_stock_threshold"] == 7

    # Product with explicit min_stock_threshold overrides business default
    p_override = await client.post(
        "/api/v1/products",
        headers=admin_h,
        json={
            "name": "Override Threshold Item",
            "sku": "OVR-001",
            "purchase_price": "100.00",
            "selling_price": "150.00",
            "opening_stock": 2,
            "min_stock_threshold": 3,
            "unit": "pcs",
        },
    )
    assert p_override.status_code == 201
    assert p_override.json()["min_stock_threshold"] == 3
    override_id = p_override.json()["id"]

    # Archive product -> reconcile must NOT create alerts for archived product
    del_resp = await client.delete(f"/api/v1/products/{override_id}", headers=admin_h)
    assert del_resp.status_code == 200
    before = (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"]
    rec = await client.post("/api/v1/notifications/reconcile", headers=admin_h)
    assert rec.status_code == 200
    assert (await client.get("/api/v1/notifications", headers=admin_h)).json()["total"] == before


@pytest.mark.asyncio
async def test_notification_cross_business_isolation_and_staff_reconcile_forbidden(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    users = await _setup_business_with_users(client)
    admin_h = users["admin"]
    staff_h = users["staff"]

    # Staff cannot reconcile
    rec_staff = await client.post("/api/v1/notifications/reconcile", headers=staff_h)
    assert rec_staff.status_code == 403

    # Create isolated second business + admin + notification directly in DB
    admin_role = (await db_session.execute(select(Role).where(Role.name == "admin"))).scalar_one()
    other_biz = Business(name="Other Business", singleton_guard=False)
    db_session.add(other_biz)
    await db_session.flush()
    db_session.add(BusinessSetting(business_id=other_biz.id))
    other_admin = User(
        business_id=other_biz.id,
        role_id=admin_role.id,
        email="other-admin@biz.np",
        full_name="Other Admin",
        password_hash=hash_password("OtherPass123!"),
        is_active=True,
    )
    db_session.add(other_admin)
    await db_session.flush()

    other_notif = Notification(
        business_id=other_biz.id,
        recipient_id=other_admin.id,
        event_type="LOW_STOCK",
        title="Other Biz Alert",
        message="Private alert",
    )
    db_session.add(other_notif)
    await db_session.commit()

    # Business A admin cannot access or mutate Business B's notification
    assert (
        await client.get(f"/api/v1/notifications/{other_notif.id}", headers=admin_h)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/notifications/{other_notif.id}/read", headers=admin_h)
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/notifications/{other_notif.id}", headers=admin_h)
    ).status_code == 404

    # Business B admin sees only their own notification
    other_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "other-admin@biz.np", "password": "OtherPass123!"},
    )
    assert other_login.status_code == 200
    other_token = other_login.json()["access_token"]
    other_h = {"Authorization": f"Bearer {other_token}"}
    other_list = (await client.get("/api/v1/notifications", headers=other_h)).json()
    assert other_list["total"] == 1
    assert other_list["items"][0]["id"] == str(other_notif.id)
