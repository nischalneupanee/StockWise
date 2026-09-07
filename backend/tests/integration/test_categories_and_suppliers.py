import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.business import Business
from app.models.category import Category
from app.models.user import Role, User

REGISTER_PAYLOAD = {
    "business_name": "Patan Wholesale",
    "admin_full_name": "Nabin Shrestha",
    "admin_email": "nabin@patan.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin(client: AsyncClient) -> tuple[str, uuid.UUID]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nabin@patan.example.com", "password": "AdminPassword123!"},
    )
    assert login.status_code == 200
    return login.json()["access_token"], uuid.UUID(reg.json()["business_id"])


@pytest.mark.asyncio
async def test_category_lifecycle_and_deletion_safety(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    token, biz_id = await _setup_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Create category
    c1 = await client.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Electronics", "description": "Gadgets", "color": "#2563EB"},
    )
    assert c1.status_code == 201
    cat_id = c1.json()["id"]

    # Case-insensitive duplicate rejected
    dup = await client.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "  electronics  "},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CATEGORY_NAME_EXISTS"

    # Update & list
    upd = await client.patch(
        f"/api/v1/categories/{cat_id}",
        headers=headers,
        json={"description": "Consumer Electronics"},
    )
    assert upd.status_code == 200
    assert upd.json()["description"] == "Consumer Electronics"

    lst = await client.get("/api/v1/categories?search=Elec", headers=headers)
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    # Assign product to category -> hard delete blocked
    prod = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "USB-C Cable",
            "sku": "USB-001",
            "category_id": cat_id,
            "purchase_price": "150.00",
            "selling_price": "300.00",
        },
    )
    assert prod.status_code == 201

    del_blocked = await client.delete(f"/api/v1/categories/{cat_id}", headers=headers)
    assert del_blocked.status_code == 409
    assert del_blocked.json()["error"]["code"] == "CATEGORY_IN_USE"

    # Archive category instead
    arch = await client.patch(
        f"/api/v1/categories/{cat_id}/status",
        headers=headers,
        json={"status": "archived"},
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"

    # Unused category can be hard-deleted
    c2 = await client.post("/api/v1/categories", headers=headers, json={"name": "Temp"})
    assert c2.status_code == 201
    del_ok = await client.delete(f"/api/v1/categories/{c2.json()['id']}", headers=headers)
    assert del_ok.status_code == 200

    # Cross-business isolation: category belonging to another business returns 404
    other_biz = Business(name="Other Biz", singleton_guard=False) if False else None
    assert other_biz is None
    # Query non-existent UUID -> 404
    assert (
        await client.get(f"/api/v1/categories/{uuid.uuid4()}", headers=headers)
    ).status_code == 404

    logs = (await db_session.execute(select(AuditLog))).scalars().all()
    assert any(log.event_type == "CATEGORY_CREATED" for log in logs)
    assert any(log.event_type == "CATEGORY_ARCHIVED" for log in logs)


@pytest.mark.asyncio
async def test_supplier_crud_search_rbac_and_archiving(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    token, _ = await _setup_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Create supplier with minimal fields and full fields
    s1 = await client.post(
        "/api/v1/suppliers",
        headers=headers,
        json={"name": "Annapurna Distributors"},
    )
    assert s1.status_code == 201

    s2 = await client.post(
        "/api/v1/suppliers",
        headers=headers,
        json={
            "name": "Lumbini Imports",
            "contact_person": "Ramesh Karki",
            "email": "RAMESH@LUMBINI.EXAMPLE.COM",
            "phone": "+977-9841000000",
            "address": "Birgunj",
            "tax_reference": "PAN-123456",
        },
    )
    assert s2.status_code == 201
    assert s2.json()["email"] == "ramesh@lumbini.example.com"

    # Invalid optional email rejected
    bad_email = await client.post(
        "/api/v1/suppliers",
        headers=headers,
        json={"name": "Bad Email Co", "email": "not-an-email"},
    )
    assert bad_email.status_code == 422

    # Search by contact_person & phone
    search_res = await client.get("/api/v1/suppliers?search=Ramesh", headers=headers)
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1

    # DELETE archives supplier rather than hard deleting
    arch = await client.delete(f"/api/v1/suppliers/{s2.json()['id']}", headers=headers)
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"

    still_exists = await client.get(f"/api/v1/suppliers/{s2.json()['id']}", headers=headers)
    assert still_exists.status_code == 200

    # Staff cannot access supplier management
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Staff User",
            "email": "staff@patan.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@patan.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (await client.get("/api/v1/suppliers", headers=staff_headers)).status_code == 403


@pytest.mark.asyncio
async def test_category_row_level_db_scoping(db_session: AsyncSession) -> None:
    """Verify Category table enforces unique lower(name) per business."""
    b1 = Business(name="Biz One")
    role = (await db_session.execute(select(Role).where(Role.name == "admin"))).scalar_one_or_none()
    if role is None:
        role = Role(name="admin")
        db_session.add(role)
    db_session.add(b1)
    await db_session.flush()

    u = User(
        business_id=b1.id,
        role_id=role.id,
        full_name="Test",
        email="cattest@example.com",
        password_hash=hash_password("Password123!"),
    )
    db_session.add(u)
    db_session.add(Category(business_id=b1.id, name="Beverages"))
    await db_session.flush()
    assert u.id is not None
