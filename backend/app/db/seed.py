import asyncio
import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import close_db, get_session_factory
from app.models.business import Business, BusinessSetting
from app.models.customer import Customer
from app.models.user import Role, User

logger = logging.getLogger(__name__)

DEFAULT_ROLES: list[tuple[str, str]] = [
    ("admin", "Business owner or system administrator with full access."),
    ("manager", "Operations manager for inventory, purchasing, sales, and reports."),
    ("staff", "Frontline associate for sales and basic customer operations."),
]


async def seed_roles(session: AsyncSession) -> dict[str, Role]:
    """Ensure default RBAC roles exist and return a name -> Role mapping."""
    roles_map: dict[str, Role] = {}
    for role_name, description in DEFAULT_ROLES:
        result = await session.execute(select(Role).where(Role.name == role_name))
        role = result.scalar_one_or_none()
        if role is None:
            role = Role(name=role_name, description=description)
            session.add(role)
            await session.flush()
            logger.info("Created role '%s'", role_name)
        roles_map[role_name] = role
    return roles_map


async def seed_development_data(session: AsyncSession) -> None:
    """Idempotently seed roles, a development business, settings, and an admin user."""
    settings = get_settings()
    if settings.APP_ENV != "development":
        raise RuntimeError(f"Development seeding is forbidden in APP_ENV='{settings.APP_ENV}'.")
    if not settings.DEV_SEED_ADMIN_PASSWORD or settings.DEV_SEED_ADMIN_PASSWORD.startswith(
        "REPLACE_WITH_"
    ):
        raise RuntimeError(
            "DEV_SEED_ADMIN_PASSWORD must be set to a real value in your local .env."
        )

    roles_map = await seed_roles(session)

    biz_result = await session.execute(select(Business).limit(1))
    business = biz_result.scalar_one_or_none()
    if business is None:
        business = Business(name=settings.DEV_SEED_BUSINESS_NAME)
        session.add(business)
        await session.flush()
        logger.info("Created development business '%s'", business.name)

    settings_result = await session.execute(
        select(BusinessSetting).where(BusinessSetting.business_id == business.id)
    )
    if settings_result.scalar_one_or_none() is None:
        biz_settings = BusinessSetting(
            business_id=business.id,
            currency_code=settings.DEFAULT_CURRENCY,
            currency_symbol=settings.DEFAULT_CURRENCY_SYMBOL,
            timezone=settings.DEFAULT_TIMEZONE,
            default_tax_rate=Decimal("0.00"),
            invoice_prefix="INV",
            next_invoice_seq=1,
            default_low_stock_threshold=10,
        )
        session.add(biz_settings)
        await session.flush()
        logger.info("Created default business settings for '%s'", business.name)

    admin_email = settings.DEV_SEED_ADMIN_EMAIL.strip().lower()
    user_result = await session.execute(select(User).where(User.email == admin_email))
    if user_result.scalar_one_or_none() is None:
        admin_user = User(
            business_id=business.id,
            role_id=roles_map["admin"].id,
            full_name=settings.DEV_SEED_ADMIN_NAME,
            email=admin_email,
            password_hash=hash_password(settings.DEV_SEED_ADMIN_PASSWORD),
            is_active=True,
            is_initial_admin=True,
        )
        session.add(admin_user)
        await session.flush()
        logger.info("Created development admin user '%s'", admin_email)

    walk_in_result = await session.execute(
        select(Customer).where(Customer.business_id == business.id, Customer.is_walk_in.is_(True))
    )
    if walk_in_result.scalar_one_or_none() is None:
        session.add(
            Customer(
                business_id=business.id,
                name="Walk-in Customer",
                is_walk_in=True,
                status="active",
            )
        )
        await session.flush()
        logger.info("Created default Walk-in Customer for '%s'", business.name)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    session_factory = get_session_factory()
    try:
        async with session_factory() as session, session.begin():
            await seed_development_data(session)
        logger.info("Development database seeding completed successfully.")
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
