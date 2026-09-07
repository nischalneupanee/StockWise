import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventory import InventoryMovement

REGISTER_PAYLOAD = {
    "business_name": "Pokhara Retail",
    "admin_full_name": "Bikash Adhikari",
    "admin_email": "bikash@pokhara.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin_and_category(client: AsyncClient) -> tuple[dict[str, str], str]:
    await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bikash@pokhara.example.com", "password": "AdminPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cat = await client.post("/api/v1/categories", headers=headers, json={"name": "Hardware"})
    return headers, cat.json()["id"]


@pytest.mark.asyncio
async def test_product_crud_constraints_and_filtering(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, cat_id = await _setup_admin_and_category(client)

    # Create product with opening_stock=25
    p1 = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Cordless Drill",
            "sku": " drl-100 ",
            "barcode": "8901234567890",
            "category_id": cat_id,
            "purchase_price": "4500.00",
            "selling_price": "6200.00",
            "min_stock_threshold": 5,
            "opening_stock": 25,
        },
    )
    assert p1.status_code == 201
    p1_data = p1.json()
    assert p1_data["sku"] == "DRL-100"
    assert p1_data["current_stock"] == 25
    assert p1_data["stock_status"] == "in_stock"

    # Verify OPENING_STOCK movement created
    movements = (
        (
            await db_session.execute(
                select(InventoryMovement).where(
                    InventoryMovement.product_id == uuid.UUID(p1_data["id"])
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(movements) == 1
    assert movements[0].movement_type == "OPENING_STOCK"
    assert movements[0].quantity_change == 25

    # Duplicate SKU & duplicate barcode rejected
    dup_sku = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Another Drill",
            "sku": "DRL-100",
            "purchase_price": "100.00",
            "selling_price": "200.00",
        },
    )
    assert dup_sku.status_code == 409
    assert dup_sku.json()["error"]["code"] == "DUPLICATE_SKU"

    dup_barcode = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Barcode Clone",
            "sku": "DRL-101",
            "barcode": "8901234567890",
            "purchase_price": "100.00",
            "selling_price": "200.00",
        },
    )
    assert dup_barcode.status_code == 409
    assert dup_barcode.json()["error"]["code"] == "DUPLICATE_BARCODE"

    # Multiple products with null barcode allowed + default zero stock
    p2 = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Hammer",
            "sku": "HMR-01",
            "purchase_price": "300.00",
            "selling_price": "500.00",
            "min_stock_threshold": 10,
        },
    )
    assert p2.status_code == 201
    assert p2.json()["current_stock"] == 0
    assert p2.json()["stock_status"] == "out_of_stock"

    # Negative price or negative opening_stock rejected
    assert (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Bad Price",
                "sku": "BAD-1",
                "purchase_price": "-10.00",
                "selling_price": "10.00",
            },
        )
    ).status_code == 422

    # Direct stock modification via PATCH /products/{id} rejected
    direct_stock_edit = await client.patch(
        f"/api/v1/products/{p1_data['id']}",
        headers=headers,
        json={"current_stock": 999},
    )
    assert direct_stock_edit.status_code == 422

    # Archived category cannot be assigned
    arch_cat = await client.post("/api/v1/categories", headers=headers, json={"name": "Old Cat"})
    arch_cat_id = arch_cat.json()["id"]
    await client.patch(
        f"/api/v1/categories/{arch_cat_id}/status",
        headers=headers,
        json={"status": "archived"},
    )
    assign_arch = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Orphan",
            "sku": "ORP-1",
            "category_id": arch_cat_id,
            "purchase_price": "10.00",
            "selling_price": "20.00",
        },
    )
    assert assign_arch.status_code == 400
    assert assign_arch.json()["error"]["code"] == "ARCHIVED_CATEGORY_ASSIGNMENT"

    # Search, filter, sort, pagination
    search_res = await client.get(
        "/api/v1/products?search=DRL-100&sort_by=selling_price&sort_order=desc",
        headers=headers,
    )
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1

    out_res = await client.get("/api/v1/products?out_of_stock=true", headers=headers)
    assert out_res.json()["total"] == 1
    assert out_res.json()["items"][0]["sku"] == "HMR-01"

    # DELETE archives product
    arch_prod = await client.delete(f"/api/v1/products/{p2.json()['id']}", headers=headers)
    assert arch_prod.status_code == 200
    assert arch_prod.json()["status"] == "archived"

    # Staff can read products but cannot create/update
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Cashier",
            "email": "cashier@pokhara.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "cashier@pokhara.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (await client.get("/api/v1/products", headers=staff_headers)).status_code == 200
    assert (
        await client.post(
            "/api/v1/products",
            headers=staff_headers,
            json={
                "name": "Unauthorized",
                "sku": "UNAUTH-1",
                "purchase_price": "10.00",
                "selling_price": "20.00",
            },
        )
    ).status_code == 403
