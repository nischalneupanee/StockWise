import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.seed_demo import seed_demo_data
from app.models.business import BusinessSetting
from app.models.inventory import InventoryMovement
from app.models.product import Product
from app.models.sale import Sale


@pytest.mark.asyncio
async def test_seed_demo_rejects_non_development_env(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("JWT_SECRET_KEY", "a" * 40)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="forbidden"):
            await seed_demo_data(db_session)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_seed_demo_idempotent_and_ledger_consistent(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DEV_SEED_ADMIN_PASSWORD", "DevSeedPass123!")
    get_settings.cache_clear()
    try:
        first = await seed_demo_data(db_session)
        assert first is True

        second = await seed_demo_data(db_session)
        assert second is False

        # Verify every product's current_stock matches SUM(InventoryMovement.quantity_change)
        products = (await db_session.execute(select(Product))).scalars().all()
        assert len(products) == 20
        for prod in products:
            ledger_sum = int(
                (
                    await db_session.execute(
                        select(func.coalesce(func.sum(InventoryMovement.quantity_change), 0)).where(
                            InventoryMovement.product_id == prod.id
                        )
                    )
                ).scalar_one()
            )
            assert prod.current_stock == ledger_sum

        # Verify BusinessSetting.next_invoice_seq is synchronized
        biz_setting = (await db_session.execute(select(BusinessSetting))).scalar_one()
        invoiced_count = int(
            (
                await db_session.execute(
                    select(func.count(Sale.id)).where(Sale.invoice_number.is_not(None))
                )
            ).scalar_one()
        )
        assert biz_setting.next_invoice_seq == invoiced_count + 1
    finally:
        get_settings.cache_clear()
