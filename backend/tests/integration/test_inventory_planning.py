import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.business import Business, BusinessSetting
from app.models.product import Product
from app.models.sale import Sale, SaleItem, SaleStatus
from app.models.user import Role, User


async def _setup_business_and_users(client: AsyncClient) -> dict[str, dict[str, str]]:
    reg = await client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Planning Store",
            "business_email": "plan@store.np",
            "admin_full_name": "Plan Admin",
            "admin_email": "admin@plan.np",
            "password": "AdminPassword123!",
            "password_confirmation": "AdminPassword123!",
        },
    )
    assert reg.status_code == 201
    admin_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@plan.np", "password": "AdminPassword123!"},
        )
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    mgr_resp = await client.post(
        "/api/v1/employees",
        headers=admin_h,
        json={
            "full_name": "Plan Manager",
            "email": "manager@plan.np",
            "password": "ManagerPassword123!",
            "role": "manager",
        },
    )
    assert mgr_resp.status_code == 201
    mgr_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "manager@plan.np", "password": "ManagerPassword123!"},
        )
    ).json()["access_token"]

    staff_resp = await client.post(
        "/api/v1/employees",
        headers=admin_h,
        json={
            "full_name": "Plan Staff",
            "email": "staff@plan.np",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    assert staff_resp.status_code == 201
    staff_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "staff@plan.np", "password": "StaffPassword123!"},
        )
    ).json()["access_token"]

    return {
        "admin": admin_h,
        "manager": {"Authorization": f"Bearer {mgr_tok}"},
        "staff": {"Authorization": f"Bearer {staff_tok}"},
    }


async def _create_product(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    name: str,
    sku: str,
    cost: str = "100.00",
    price: str = "200.00",
    stock: int = 20,
    threshold: int = 5,
) -> dict:
    resp = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": name,
            "sku": sku,
            "purchase_price": cost,
            "selling_price": price,
            "opening_stock": stock,
            "min_stock_threshold": threshold,
            "unit": "pcs",
        },
    )
    assert resp.status_code == 201
    return resp.json()


@pytest.mark.asyncio
async def test_demand_replenishment_abc_slow_moving_and_draft_po(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]
    mgr_h = users["manager"]
    staff_h = users["staff"]

    # Staff is forbidden from all inventory-planning endpoints
    ov_staff = await client.get("/api/v1/inventory-planning/overview", headers=staff_h)
    assert ov_staff.status_code == 403
    assert (
        await client.get("/api/v1/inventory-planning/recommendations", headers=staff_h)
    ).status_code == 403
    assert (
        await client.get("/api/v1/inventory-planning/export", headers=staff_h)
    ).status_code == 403
    assert (
        await client.patch(
            "/api/v1/inventory-planning/settings",
            headers=staff_h,
            json={"default_lead_time_days": 5},
        )
    ).status_code == 403

    # Create 2 suppliers
    sup1 = (
        await client.post("/api/v1/suppliers", headers=admin_h, json={"name": "Alpha Supply"})
    ).json()["id"]
    sup2 = (
        await client.post("/api/v1/suppliers", headers=admin_h, json={"name": "Beta Supply"})
    ).json()["id"]

    # Create products:
    # 1) p_oos: 0 stock, 0 sales -> OUT_OF_STOCK + NON_MOVING (0 stock so not in slow_moving)
    # 2) p_crit: 100 stock -> sell 90 over 6 distinct days (avg 3.0/day) -> 10 left -> CRITICAL
    # 3) p_over: 500 stock -> sell 10 over 5 distinct days (avg 0.33/day) -> OVERSTOCKED
    # 4) p_never: 15 stock, 0 sales -> INSUFFICIENT_DATA + NON_MOVING
    # 5) p_formula: =BadName SKU for CSV formula injection check
    p_oos = await _create_product(
        client, admin_h, name="Empty Widget", sku="PLN-OOS", stock=0, threshold=5
    )
    p_crit = await _create_product(
        client,
        admin_h,
        name="Fast Kettle",
        sku="PLN-CRIT",
        cost="500.00",
        price="900.00",
        stock=100,
    )
    p_over = await _create_product(
        client, admin_h, name="Slow Mug", sku="PLN-OVER", cost="100.00", price="200.00", stock=500
    )
    p_never = await _create_product(
        client, admin_h, name="Never Sold", sku="PLN-NEV", cost="80.00", price="150.00", stock=15
    )
    await _create_product(
        client, admin_h, name="=SUM(1,2)", sku="PLN-CSV", cost="50.00", price="100.00", stock=10
    )

    # Assign suppliers & custom lead time to p_crit and p_oos
    assert (
        await client.patch(
            f"/api/v1/inventory-planning/products/{p_crit['id']}/config",
            headers=mgr_h,
            json={"preferred_supplier_id": sup1, "lead_time_days": 5, "safety_stock": 5},
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"/api/v1/inventory-planning/products/{p_oos['id']}/config",
            headers=mgr_h,
            json={"preferred_supplier_id": sup2},
        )
    ).status_code == 200

    # Record 6 completed sales across 6 distinct days for p_crit (total 90 sold, stock -> 10)
    # Also create a DRAFT and CANCELLED sale that must NOT count toward demand!
    admin_user = (
        await db_session.execute(select(User).where(User.email == "admin@plan.np"))
    ).scalar_one()
    now_utc = datetime.now(UTC)

    for day_offset in range(1, 7):
        sale_dt = now_utc - timedelta(days=day_offset)
        sale = Sale(
            business_id=admin_user.business_id,
            invoice_number=f"INV-TEST-{day_offset:04d}",
            status=str(SaleStatus.COMPLETED),
            payment_status="PAID",
            subtotal=Decimal("13500.00"),
            grand_total=Decimal("13500.00"),
            amount_paid=Decimal("13500.00"),
            created_by=admin_user.id,
            completed_by=admin_user.id,
            completed_at=sale_dt,
        )
        db_session.add(sale)
        await db_session.flush()
        db_session.add(
            SaleItem(
                sale_id=sale.id,
                business_id=admin_user.business_id,
                product_id=uuid.UUID(p_crit["id"]),
                product_name_snapshot=p_crit["name"],
                sku_snapshot=p_crit["sku"],
                quantity=15,
                unit_price=Decimal("900.00"),
                unit_cost=Decimal("500.00"),
                line_subtotal=Decimal("13500.00"),
                line_total=Decimal("13500.00"),
            )
        )

    # Record 5 completed sales across 5 distinct days for p_over (10 sold, stock -> 490)
    for day_offset in range(1, 6):
        sale_dt = now_utc - timedelta(days=day_offset)
        sale = Sale(
            business_id=admin_user.business_id,
            invoice_number=f"INV-OVER-{day_offset:04d}",
            status=str(SaleStatus.COMPLETED),
            payment_status="PAID",
            subtotal=Decimal("400.00"),
            grand_total=Decimal("400.00"),
            amount_paid=Decimal("400.00"),
            created_by=admin_user.id,
            completed_by=admin_user.id,
            completed_at=sale_dt,
        )
        db_session.add(sale)
        await db_session.flush()
        db_session.add(
            SaleItem(
                sale_id=sale.id,
                business_id=admin_user.business_id,
                product_id=uuid.UUID(p_over["id"]),
                product_name_snapshot=p_over["name"],
                sku_snapshot=p_over["sku"],
                quantity=2,
                unit_price=Decimal("200.00"),
                unit_cost=Decimal("100.00"),
                line_subtotal=Decimal("400.00"),
                line_total=Decimal("400.00"),
            )
        )

    # Cancelled sale for p_never (must NOT count!)
    canc_sale = Sale(
        business_id=admin_user.business_id,
        invoice_number="INV-CANC-0001",
        status=str(SaleStatus.CANCELLED),
        payment_status="UNPAID",
        subtotal=Decimal("1500.00"),
        grand_total=Decimal("1500.00"),
        created_by=admin_user.id,
        completed_at=now_utc - timedelta(days=1),
        cancelled_at=now_utc,
    )
    db_session.add(canc_sale)
    await db_session.flush()
    db_session.add(
        SaleItem(
            sale_id=canc_sale.id,
            business_id=admin_user.business_id,
            product_id=uuid.UUID(p_never["id"]),
            product_name_snapshot=p_never["name"],
            sku_snapshot=p_never["sku"],
            quantity=10,
            unit_price=Decimal("150.00"),
            unit_cost=Decimal("80.00"),
            line_subtotal=Decimal("1500.00"),
            line_total=Decimal("1500.00"),
        )
    )

    # Update cached product stocks to match sales
    crit_model = (
        await db_session.execute(select(Product).where(Product.id == uuid.UUID(p_crit["id"])))
    ).scalar_one()
    crit_model.current_stock = 10
    over_model = (
        await db_session.execute(select(Product).where(Product.id == uuid.UUID(p_over["id"])))
    ).scalar_one()
    over_model.current_stock = 490
    await db_session.commit()

    # Check Overview
    ov = (await client.get("/api/v1/inventory-planning/overview", headers=mgr_h)).json()
    assert ov["total_products_analyzed"] == 5
    assert ov["out_of_stock_count"] == 1
    assert ov["critical_stockout_risk_count"] == 1
    assert ov["overstocked_count"] == 1
    assert ov["insufficient_data_count"] == 2  # p_never and p_formula

    # Check Recommendations + Explanation
    recs = (await client.get("/api/v1/inventory-planning/recommendations", headers=mgr_h)).json()[
        "items"
    ]
    by_sku = {r["sku"]: r for r in recs}
    assert by_sku["PLN-OOS"]["health_status"] == "OUT_OF_STOCK"
    assert by_sku["PLN-CRIT"]["health_status"] == "CRITICAL"
    assert by_sku["PLN-CRIT"]["units_sold"] == 90
    assert Decimal(by_sku["PLN-CRIT"]["avg_daily_demand"]) == Decimal("3.00")
    assert by_sku["PLN-CRIT"]["suggested_quantity"] > 0
    assert by_sku["PLN-OVER"]["health_status"] == "OVERSTOCKED"
    assert by_sku["PLN-NEV"]["health_status"] == "INSUFFICIENT_DATA"

    expl = (
        await client.get(
            f"/api/v1/inventory-planning/products/{p_crit['id']}/explanation",
            headers=mgr_h,
        )
    ).json()
    assert "3.00 * 5d" in expl["formula_reorder_point"]

    # Check ABC Analysis (PLN-CRIT contributed 81,000 / 83,000 = 97.59% -> Class A)
    abc = (await client.get("/api/v1/inventory-planning/abc-analysis", headers=mgr_h)).json()
    assert abc["items"][0]["sku"] == "PLN-CRIT"
    assert abc["items"][0]["abc_class"] == "A"
    abc_by_sku = {a["sku"]: a for a in abc["items"]}
    assert abc_by_sku["PLN-NEV"]["abc_class"] == "C"

    # Check Slow-Moving (p_never and p_formula are NON_MOVING with stock > 0)
    slow = (await client.get("/api/v1/inventory-planning/slow-moving", headers=mgr_h)).json()
    slow_skus = {s["sku"]: s for s in slow["items"]}
    assert "PLN-NEV" in slow_skus
    assert slow_skus["PLN-NEV"]["classification"] == "NON_MOVING"
    assert Decimal(slow_skus["PLN-NEV"]["stock_value"]) == Decimal("1200.00")

    # Check CSV export + formula sanitization
    csv_resp = await client.get(
        "/api/v1/inventory-planning/export",
        headers=mgr_h,
        params={"report": "recommendations", "period_days": 30},
    )
    assert csv_resp.status_code == 200
    assert "'=SUM(1,2)" in csv_resp.text

    # Purchase planning: reject missing supplier (p_never has no supplier)
    missing_sup = await client.post(
        "/api/v1/inventory-planning/draft-purchases",
        headers=mgr_h,
        json={"items": [{"product_id": p_never["id"], "quantity": 5}]},
    )
    assert missing_sup.status_code == 400
    assert missing_sup.json()["error"]["code"] == "SUPPLIER_REQUIRED"

    # Create grouped draft POs across sup1 (p_crit) and sup2 (p_oos) without changing stock
    draft_po = await client.post(
        "/api/v1/inventory-planning/draft-purchases",
        headers=mgr_h,
        json={
            "items": [
                {"product_id": p_crit["id"], "quantity": 50},
                {"product_id": p_oos["id"], "quantity": 10},
            ]
        },
    )
    assert draft_po.status_code == 201
    created = draft_po.json()["created_purchases"]
    assert len(created) == 2
    assert (await client.get(f"/api/v1/products/{p_oos['id']}", headers=admin_h)).json()[
        "current_stock"
    ] == 0


@pytest.mark.asyncio
async def test_inventory_planning_cross_business_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]
    prod = await _create_product(client, admin_h, name="Iso Item", sku="ISO-001")

    admin_role = (await db_session.execute(select(Role).where(Role.name == "admin"))).scalar_one()
    other_biz = Business(name="Other Plan Biz", singleton_guard=False)
    db_session.add(other_biz)
    await db_session.flush()
    db_session.add(BusinessSetting(business_id=other_biz.id))
    other_admin = User(
        business_id=other_biz.id,
        role_id=admin_role.id,
        email="other@plan.np",
        full_name="Other Plan Admin",
        password_hash=hash_password("OtherPlan123!"),
        is_active=True,
    )
    db_session.add(other_admin)
    await db_session.commit()

    other_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "other@plan.np", "password": "OtherPlan123!"},
        )
    ).json()["access_token"]
    other_h = {"Authorization": f"Bearer {other_tok}"}

    assert (
        await client.get(
            f"/api/v1/inventory-planning/products/{prod['id']}/explanation",
            headers=other_h,
        )
    ).status_code == 404
