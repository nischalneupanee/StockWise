import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient

REGISTER_PAYLOAD = {
    "business_name": "Lalitpur Analytics",
    "admin_full_name": "Kiran Maharjan",
    "admin_email": "kiran@lalitpur.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin(client: AsyncClient) -> dict[str, str]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "kiran@lalitpur.example.com", "password": "AdminPassword123!"},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_dashboard_empty_business(client: AsyncClient) -> None:
    headers = await _setup_admin(client)
    res = await client.get("/api/v1/dashboard/overview?preset=last_30_days", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert Decimal(data["sales"]["net_sales"]) == Decimal("0.00")
    assert data["sales"]["net_sales_change_pct"] is None
    assert data["inventory"]["total_active_products"] == 0
    assert data["purchasing"]["total_purchases"] == 0
    assert data["customers"]["total_active_customers"] == 1  # Walk-in Customer


@pytest.mark.asyncio
async def test_reports_exports_and_rbac(client: AsyncClient) -> None:
    headers = await _setup_admin(client)

    # Create category, supplier, and 3 products (including 1 formula-named & 1 zero-cost stocked)
    cat = (await client.post("/api/v1/categories", headers=headers, json={"name": "Snacks"})).json()
    sup = (
        await client.post("/api/v1/suppliers", headers=headers, json={"name": "Valley Supply"})
    ).json()

    p1 = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "=Chips Masala",
                "sku": "CHP-01",
                "category_id": cat["id"],
                "purchase_price": "40.00",
                "selling_price": "60.00",
                "min_stock_threshold": 5,
                "opening_stock": 20,
            },
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Zero Cost Item",
                "sku": "ZRO-01",
                "purchase_price": "0.00",
                "selling_price": "50.00",
                "min_stock_threshold": 5,
                "opening_stock": 4,
            },
        )
    ).json()
    await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Out Item",
            "sku": "OUT-01",
            "purchase_price": "10.00",
            "selling_price": "20.00",
            "opening_stock": 0,
        },
    )

    # Create & partially receive a purchase for p1
    po = (
        await client.post(
            "/api/v1/purchases",
            headers=headers,
            json={
                "supplier_id": sup["id"],
                "order_date": "2026-09-15",
                "items": [{"product_id": p1["id"], "ordered_quantity": 10, "unit_cost": "40.00"}],
            },
        )
    ).json()
    await client.post(f"/api/v1/purchases/{po['id']}/order", headers=headers)
    await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "received_date": "2026-09-15",
            "items": [{"purchase_item_id": po["items"][0]["id"], "received_quantity": 5}],
        },
    )

    # Complete sale 1 (5 x p1 = 300.00, paid 200.00) and return 1 unit (60.00)
    s1 = (
        await client.post(
            "/api/v1/sales",
            headers=headers,
            json={"items": [{"product_id": p1["id"], "quantity": 5}]},
        )
    ).json()
    s1_comp = (
        await client.post(
            f"/api/v1/sales/{s1['id']}/complete",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
            json={"initial_payment": {"amount": "200.00", "payment_method": "cash"}},
        )
    ).json()
    await client.post(
        f"/api/v1/sales/{s1['id']}/returns",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "reason": "1 damaged pack",
            "issue_refund": True,
            "refund_method": "cash",
            "items": [
                {
                    "sale_item_id": s1_comp["items"][0]["id"],
                    "quantity_returned": 1,
                    "restock_eligible": False,
                }
            ],
        },
    )

    # Complete & cancel sale 2 (must be excluded from sales revenue!)
    s2 = (
        await client.post(
            "/api/v1/sales",
            headers=headers,
            json={"items": [{"product_id": p2["id"], "quantity": 1}]},
        )
    ).json()
    await client.post(
        f"/api/v1/sales/{s2['id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    await client.post(
        f"/api/v1/sales/{s2['id']}/cancel",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"reason": "Cancelled test"},
    )

    # Verify Dashboard Overview
    dash = (await client.get("/api/v1/dashboard/overview?preset=today", headers=headers)).json()
    assert dash["sales"]["completed_sales_count"] == 1
    assert Decimal(dash["sales"]["gross_sales"]) == Decimal("300.00")
    assert Decimal(dash["sales"]["accepted_returns"]) == Decimal("60.00")
    assert Decimal(dash["sales"]["net_sales"]) == Decimal("240.00")
    assert Decimal(dash["financial"]["payments_collected"]) == Decimal("200.00")
    assert Decimal(dash["financial"]["refunds_recorded"]) == Decimal("60.00")
    assert Decimal(dash["financial"]["net_collected"]) == Decimal("140.00")
    assert Decimal(dash["financial"]["outstanding_receivables"]) == Decimal("100.00")

    # Verify Sales Report
    sales_rep = (
        await client.get("/api/v1/reports/sales?preset=today&group_by=day", headers=headers)
    ).json()
    assert sales_rep["transactions_count"] == 1
    assert len(sales_rep["by_payment_method"]) == 1
    assert sales_rep["top_products_by_quantity"][0]["sku"] == "CHP-01"

    # Verify Inventory Report
    inv_rep = (await client.get("/api/v1/reports/inventory?preset=today", headers=headers)).json()
    assert inv_rep["zero_cost_stocked_products_count"] == 1
    assert inv_rep["movement_summary"]["received_units"] >= 25
    assert inv_rep["movement_summary"]["sold_units"] >= 5

    # Verify Purchase Report
    pur_rep = (
        await client.get(
            "/api/v1/reports/purchases?preset=custom&start_date=2026-09-15&end_date=2026-09-15",
            headers=headers,
        )
    ).json()
    assert pur_rep["partially_received_count"] == 1
    assert Decimal(pur_rep["ordered_value"]) == Decimal("400.00")
    assert Decimal(pur_rep["received_value"]) == Decimal("200.00")
    assert Decimal(pur_rep["outstanding_value"]) == Decimal("200.00")

    # Verify Product & Customer Reports
    prod_rep = (await client.get("/api/v1/reports/products?preset=today", headers=headers)).json()
    assert len(prod_rep["best_selling"]) == 1
    assert len(prod_rep["no_sales_in_period"]) == 2

    cust_rep = (await client.get("/api/v1/reports/customers?preset=today", headers=headers)).json()
    assert len(cust_rep["top_customers"]) == 1

    # Verify CSV Exports + Formula Injection Sanitization + PDF Export
    prod_csv = await client.get("/api/v1/reports/products/export?preset=today", headers=headers)
    assert prod_csv.status_code == 200
    assert "text/csv" in prod_csv.headers["content-type"]
    assert "'=Chips Masala" in prod_csv.text

    sales_pdf = await client.get(
        "/api/v1/reports/sales/export?preset=today&format=pdf", headers=headers
    )
    assert sales_pdf.status_code == 200
    assert sales_pdf.headers["content-type"] == "application/pdf"
    assert sales_pdf.content.startswith(b"%PDF-")

    for ep in (
        "/api/v1/reports/sales/export?preset=today",
        "/api/v1/reports/inventory/export?preset=today",
        "/api/v1/reports/purchases/export?preset=custom&start_date=2026-09-15&end_date=2026-09-15",
        "/api/v1/reports/customers/export?preset=today",
    ):
        r = await client.get(ep, headers=headers)
        assert r.status_code == 200

    # Verify Staff RBAC: allowed on dashboard, forbidden (403) on /reports/*
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Staff",
            "email": "staff@lalitpur.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@lalitpur.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (
        await client.get("/api/v1/dashboard/overview", headers=staff_headers)
    ).status_code == 200
    assert (await client.get("/api/v1/reports/sales", headers=staff_headers)).status_code == 403
    assert (
        await client.get("/api/v1/reports/customers/export", headers=staff_headers)
    ).status_code == 403
