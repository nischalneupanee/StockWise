import asyncio
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.seed import seed_development_data, seed_roles
from app.db.session import close_db, get_session_factory
from app.models.business import Business, BusinessSetting
from app.models.category import Category
from app.models.customer import Customer
from app.models.inventory import InventoryMovement, MovementType
from app.models.product import Product
from app.models.purchase import (
    Purchase,
    PurchaseItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseStatus,
)
from app.models.sale import (
    Payment,
    PaymentMethod,
    PaymentStatus,
    Refund,
    RefundStatus,
    ReturnItem,
    ReturnStatus,
    Sale,
    SaleItem,
    SaleReturn,
    SaleStatus,
)
from app.models.supplier import Supplier
from app.models.supplier_finance import (
    SupplierCreditStatus,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierPaymentMethod,
    SupplierPaymentStatus,
    SupplierReturn,
    SupplierReturnItem,
    SupplierReturnStatus,
)
from app.models.user import User
from app.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)


def _apply_movement(
    session: AsyncSession,
    *,
    business_id: uuid.UUID,
    product: Product,
    movement_type: MovementType,
    delta: int,
    unit_cost: Decimal | None,
    reason: str,
    actor_id: uuid.UUID,
    created_at: datetime,
    reference_type: str | None = None,
    reference_id: uuid.UUID | None = None,
) -> InventoryMovement:
    prev_qty = product.current_stock
    new_qty = prev_qty + delta
    if new_qty < 0:
        raise RuntimeError(
            f"Demo seed invariant violated: {product.sku} stock would become {new_qty}"
        )
    product.current_stock = new_qty
    mov = InventoryMovement(
        business_id=business_id,
        product_id=product.id,
        movement_type=str(movement_type),
        quantity_change=delta,
        previous_quantity=prev_qty,
        new_quantity=new_qty,
        unit_cost_snapshot=unit_cost,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        actor_id=actor_id,
        created_at=created_at,
    )
    session.add(mov)
    return mov


async def seed_demo_data(session: AsyncSession) -> bool:
    """Populate realistic, ledger-consistent demo data in development mode only.

    Returns True if demo data was seeded, or False if already present.
    """
    settings = get_settings()
    if settings.APP_ENV != "development":
        raise RuntimeError(f"Demo seeding is forbidden in APP_ENV='{settings.APP_ENV}'.")

    await seed_development_data(session)

    business = (await session.execute(select(Business).limit(1))).scalar_one()
    biz_settings = (
        await session.execute(
            select(BusinessSetting).where(BusinessSetting.business_id == business.id)
        )
    ).scalar_one()

    existing_prod_count = int(
        (
            await session.execute(
                select(func.count(Product.id)).where(Product.business_id == business.id)
            )
        ).scalar_one()
    )
    if existing_prod_count >= 18:
        admin_user = (
            await session.execute(
                select(User)
                .where(User.business_id == business.id, User.is_initial_admin.is_(True))
                .limit(1)
            )
        ).scalar_one()
        finance_seeded = await _seed_supplier_finance_demo(
            session,
            business=business,
            biz_settings=biz_settings,
            admin_user=admin_user,
        )
        if finance_seeded:
            return True
        logger.info(
            "Demo dataset already seeded (%d products found); skipping.",
            existing_prod_count,
        )
        return False

    roles_map = await seed_roles(session)
    admin_user = (
        await session.execute(
            select(User)
            .where(User.business_id == business.id, User.is_initial_admin.is_(True))
            .limit(1)
        )
    ).scalar_one()

    now_utc = datetime.now(UTC)
    biz_tz = ZoneInfo(biz_settings.timezone)
    biz_year = now_utc.astimezone(biz_tz).year

    # 1. Employees (2 managers, 2 staff)
    emp_password = os.environ.get("DEV_SEED_EMPLOYEE_PASSWORD") or settings.DEV_SEED_ADMIN_PASSWORD
    emp_specs = [
        ("Sita Adhikari", "manager1@example.com", "manager", "+977 9841200001"),
        ("Bikash Shrestha", "manager2@example.com", "manager", "+977 9841200002"),
        ("Nabin Tamang", "staff1@example.com", "staff", "+977 9841200003"),
        ("Anita Rai", "staff2@example.com", "staff", "+977 9841200004"),
    ]
    employees: list[User] = []
    for full_name, email, role_name, phone in emp_specs:
        existing_emp = (
            await session.execute(select(User).where(User.email == email))
        ).scalar_one_or_none()
        if existing_emp is None:
            emp = User(
                business_id=business.id,
                role_id=roles_map[role_name].id,
                full_name=full_name,
                email=email,
                phone=phone,
                password_hash=hash_password(emp_password),
                is_active=True,
                is_initial_admin=False,
            )
            session.add(emp)
            await session.flush()
            employees.append(emp)
        else:
            employees.append(existing_emp)

    manager_user = employees[0]

    # 2. Categories (6)
    cat_specs = [
        ("Electronics", "Chargers, cables, and small electronics", "#2563eb"),
        ("Stationery & Office", "Notebooks, pens, and office supplies", "#0d9488"),
        ("Beverages & Snacks", "Packaged tea, coffee, and snacks", "#d97706"),
        ("Home & Kitchen", "Everyday kitchenware and storage", "#7c3aed"),
        ("Personal Care", "Soaps, sanitizers, and grooming essentials", "#db2777"),
        ("Accessories", "Bags, wallets, and lifestyle accessories", "#475569"),
    ]
    categories: dict[str, Category] = {}
    for name, desc, color in cat_specs:
        cat = (
            await session.execute(
                select(Category).where(
                    Category.business_id == business.id,
                    func.lower(Category.name) == name.lower(),
                )
            )
        ).scalar_one_or_none()
        if cat is None:
            cat = Category(
                business_id=business.id,
                name=name,
                description=desc,
                color=color,
                status="active",
            )
            session.add(cat)
            await session.flush()
        categories[name] = cat

    # 3. Suppliers (4 active, 1 archived)
    sup_specs = [
        (
            "Himalayan Tech Distributors",
            "Prakash Joshi",
            "sales@himalayantech.np",
            "+977 01-4220101",
            "New Road, Kathmandu",
            "active",
        ),
        (
            "Kathmandu Paper & Craft",
            "Meena Shakya",
            "orders@ktmpaper.np",
            "+977 01-5520202",
            "Patan Industrial Estate",
            "active",
        ),
        (
            "Valley FMCG Wholesale",
            "Raju KC",
            "dispatch@valleyfmcg.np",
            "+977 01-4430303",
            "Kalimati, Kathmandu",
            "active",
        ),
        (
            "Everest Homeware Co.",
            "Sunita Thapa",
            "info@everesthome.np",
            "+977 01-4780404",
            "Chabahil, Kathmandu",
            "active",
        ),
        (
            "Old Patan Imports",
            "Kiran Tuladhar",
            "legacy@oldpatan.np",
            "+977 01-5530505",
            "Mangalbazar, Lalitpur",
            "archived",
        ),
    ]
    suppliers: dict[str, Supplier] = {}
    for name, contact, email, phone, addr, status in sup_specs:
        sup = Supplier(
            business_id=business.id,
            name=name,
            contact_person=contact,
            email=email,
            phone=phone,
            address=addr,
            status=status,
            archived_at=now_utc - timedelta(days=20) if status == "archived" else None,
        )
        session.add(sup)
        await session.flush()
        suppliers[name] = sup

    # 4. Products (20 SKUs with varied stock profiles)
    prod_specs = [
        (
            "USB-C Fast Charger 20W",
            "SW-ELEC-001",
            "890100000001",
            "Electronics",
            "750.00",
            "1250.00",
            40,
            8,
            "pcs",
            "active",
        ),
        (
            "Braided USB-C Cable 1.5m",
            "SW-ELEC-002",
            "890100000002",
            "Electronics",
            "220.00",
            "450.00",
            55,
            10,
            "pcs",
            "active",
        ),
        (
            "Wireless Optical Mouse",
            "SW-ELEC-003",
            "890100000003",
            "Electronics",
            "680.00",
            "1150.00",
            30,
            6,
            "pcs",
            "active",
        ),
        (
            "A4 Copier Paper 500 Sheets",
            "SW-STAT-001",
            "890100000004",
            "Stationery & Office",
            "420.00",
            "650.00",
            60,
            12,
            "ream",
            "active",
        ),
        (
            "Spiral Notebook A5 Ruled",
            "SW-STAT-002",
            "890100000005",
            "Stationery & Office",
            "95.00",
            "180.00",
            80,
            15,
            "pcs",
            "active",
        ),
        (
            "Gel Pen Box (12 pcs)",
            "SW-STAT-003",
            "890100000006",
            "Stationery & Office",
            "160.00",
            "300.00",
            45,
            10,
            "box",
            "active",
        ),
        (
            "Ilam Orthodox Green Tea 100g",
            "SW-BEV-001",
            "890100000007",
            "Beverages & Snacks",
            "180.00",
            "320.00",
            50,
            10,
            "pack",
            "active",
        ),
        (
            "Himalayan Arabica Coffee 250g",
            "SW-BEV-002",
            "890100000008",
            "Beverages & Snacks",
            "520.00",
            "850.00",
            35,
            8,
            "pack",
            "active",
        ),
        (
            "Stainless Steel Flask 750ml",
            "SW-HOME-001",
            "890100000009",
            "Home & Kitchen",
            "650.00",
            "1100.00",
            28,
            6,
            "pcs",
            "active",
        ),
        (
            "Glass Food Storage Set (3 pcs)",
            "SW-HOME-002",
            "890100000010",
            "Home & Kitchen",
            "890.00",
            "1450.00",
            22,
            5,
            "set",
            "active",
        ),
        (
            "Herbal Hand Wash 500ml",
            "SW-CARE-001",
            "890100000011",
            "Personal Care",
            "175.00",
            "310.00",
            45,
            10,
            "bottle",
            "active",
        ),
        (
            "Canvas Laptop Sleeve 15-inch",
            "SW-ACC-001",
            "890100000012",
            "Accessories",
            "720.00",
            "1290.00",
            25,
            5,
            "pcs",
            "active",
        ),
        # Low-stock after sales (4)
        (
            "Bluetooth Portable Speaker",
            "SW-ELEC-004",
            "890100000013",
            "Electronics",
            "1650.00",
            "2600.00",
            8,
            6,
            "pcs",
            "active",
        ),
        (
            "Desk Organizer Metal Mesh",
            "SW-STAT-004",
            "890100000014",
            "Stationery & Office",
            "380.00",
            "690.00",
            7,
            5,
            "pcs",
            "active",
        ),
        (
            "Roasted Almond Mix 200g",
            "SW-BEV-003",
            "890100000015",
            "Beverages & Snacks",
            "340.00",
            "550.00",
            9,
            8,
            "pack",
            "active",
        ),
        (
            "Ceramic Coffee Mug 350ml",
            "SW-HOME-003",
            "890100000016",
            "Home & Kitchen",
            "210.00",
            "400.00",
            6,
            5,
            "pcs",
            "active",
        ),
        # Out-of-stock after sales (2)
        (
            "Power Bank 10000mAh",
            "SW-ELEC-005",
            "890100000017",
            "Electronics",
            "1400.00",
            "2250.00",
            4,
            5,
            "pcs",
            "active",
        ),
        (
            "Travel Toiletry Pouch",
            "SW-ACC-002",
            "890100000018",
            "Accessories",
            "290.00",
            "520.00",
            3,
            5,
            "pcs",
            "active",
        ),
        # Archived products (2)
        (
            "Micro-USB Legacy Cable 1m",
            "SW-ELEC-901",
            "890100000019",
            "Electronics",
            "90.00",
            "180.00",
            5,
            5,
            "pcs",
            "archived",
        ),
        (
            "Plastic Desk Tray (Discontinued)",
            "SW-STAT-901",
            "890100000020",
            "Stationery & Office",
            "150.00",
            "280.00",
            0,
            5,
            "pcs",
            "archived",
        ),
    ]
    products: dict[str, Product] = {}
    opening_time = now_utc - timedelta(days=50)
    for (
        name,
        sku,
        barcode,
        cat_name,
        p_price,
        s_price,
        open_qty,
        min_t,
        unit,
        status,
    ) in prod_specs:
        prod = Product(
            business_id=business.id,
            category_id=categories[cat_name].id,
            name=name,
            sku=sku,
            barcode=barcode,
            purchase_price=Decimal(p_price),
            selling_price=Decimal(s_price),
            current_stock=0,
            min_stock_threshold=min_t,
            unit=unit,
            status=status,
            archived_at=now_utc - timedelta(days=15) if status == "archived" else None,
        )
        session.add(prod)
        await session.flush()
        if open_qty > 0:
            _apply_movement(
                session,
                business_id=business.id,
                product=prod,
                movement_type=MovementType.OPENING_STOCK,
                delta=open_qty,
                unit_cost=prod.purchase_price,
                reason="Initial demo opening stock",
                actor_id=admin_user.id,
                created_at=opening_time,
            )
        products[sku] = prod

    # 5. Customers (9 named + existing Walk-in Customer)
    walk_in = (
        await session.execute(
            select(Customer).where(
                Customer.business_id == business.id,
                Customer.is_walk_in.is_(True),
            )
        )
    ).scalar_one()

    cust_specs = [
        (
            "Ramesh Adhikari",
            "ramesh.adhikari@example.np",
            "+977 9801112233",
            "Patan, Lalitpur",
            "Regular retail buyer",
            "active",
            40,
        ),
        (
            "Sunita Maharjan",
            "sunita.m@example.np",
            "+977 9841334455",
            "Baneshwor, Kathmandu",
            "Office stationery account",
            "active",
            35,
        ),
        (
            "Everest Cafe & Bakery",
            "orders@everestcafe.np",
            "+977 9851001122",
            "Thamel, Kathmandu",
            "Wholesale beverage buyer",
            "active",
            28,
        ),
        (
            "Dipendra Karki",
            "dipendra.k@example.np",
            "+977 9813445566",
            "Bhaktapur",
            "Electronics repeat customer",
            "active",
            22,
        ),
        (
            "Pratima Poudel",
            "pratima.p@example.np",
            "+977 9849556677",
            "Koteshwor, Kathmandu",
            None,
            "active",
            18,
        ),
        (
            "Alpine Co-Working Hub",
            "admin@alpinehub.np",
            "+977 01-4411223",
            "Lazimpat, Kathmandu",
            "Monthly office supplies",
            "active",
            12,
        ),
        (
            "Suman Basnet",
            "suman.b@example.np",
            "+977 9808778899",
            "Kalanki, Kathmandu",
            None,
            "active",
            6,
        ),
        (
            "Gita Lama",
            "gita.lama@example.np",
            "+977 9843990011",
            "Boudha, Kathmandu",
            None,
            "active",
            3,
        ),
        (
            "Inactive Demo Client",
            "archived.client@example.np",
            "+977 9800009999",
            "Pokhara",
            "Archived test client",
            "archived",
            30,
        ),
    ]
    customers: list[Customer] = []
    for name, email, phone, addr, notes, status, days_ago in cust_specs:
        cust = Customer(
            business_id=business.id,
            name=name,
            email=email,
            phone=phone,
            address=addr,
            notes=notes,
            is_walk_in=False,
            status=status,
            created_at=now_utc - timedelta(days=days_ago),
            archived_at=now_utc - timedelta(days=10) if status == "archived" else None,
        )
        session.add(cust)
        await session.flush()
        customers.append(cust)

    # 6. Purchases & Receipts (6 POs)
    po_seq = biz_settings.next_purchase_seq
    rec_seq = biz_settings.next_receipt_seq

    async def _create_po(
        sup_name: str,
        status: PurchaseStatus,
        days_ago: int,
        lines: list[tuple[str, int, int, Decimal]],
    ) -> Purchase:
        nonlocal po_seq, rec_seq
        po_num = f"PO-{biz_year}-{po_seq:06d}"
        po_seq += 1
        order_dt = (now_utc - timedelta(days=days_ago)).astimezone(biz_tz).date()
        subtotal = sum((Decimal(qty) * cost for _, qty, _, cost in lines), Decimal("0.00"))
        po = Purchase(
            business_id=business.id,
            supplier_id=suppliers[sup_name].id,
            purchase_number=po_num,
            status=str(status),
            order_date=order_dt,
            expected_delivery_date=order_dt + timedelta(days=5),
            subtotal=subtotal,
            discount_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            grand_total=subtotal,
            created_by=manager_user.id,
            ordered_by=manager_user.id if status != PurchaseStatus.DRAFT else None,
            ordered_at=now_utc - timedelta(days=days_ago)
            if status != PurchaseStatus.DRAFT
            else None,
            received_at=now_utc - timedelta(days=max(1, days_ago - 2))
            if status == PurchaseStatus.RECEIVED
            else None,
            cancelled_at=now_utc - timedelta(days=max(1, days_ago - 1))
            if status == PurchaseStatus.CANCELLED
            else None,
            cancellation_reason="Supplier stock delay"
            if status == PurchaseStatus.CANCELLED
            else None,
        )
        session.add(po)
        await session.flush()

        po_items: list[tuple[PurchaseItem, int, Decimal]] = []
        for sku, ord_q, rec_q, cost in lines:
            prod = products[sku]
            line_tot = (Decimal(ord_q) * cost).quantize(Decimal("0.01"))
            pi = PurchaseItem(
                purchase_id=po.id,
                business_id=business.id,
                product_id=prod.id,
                product_name_snapshot=prod.name,
                sku_snapshot=prod.sku,
                ordered_quantity=ord_q,
                received_quantity=rec_q,
                unit_cost=cost,
                line_subtotal=line_tot,
                line_total=line_tot,
            )
            session.add(pi)
            await session.flush()
            if rec_q > 0:
                po_items.append((pi, rec_q, cost))

        if po_items:
            rec_num = f"REC-{biz_year}-{rec_seq:06d}"
            rec_seq += 1
            rec_ts = now_utc - timedelta(days=max(1, days_ago - 2))
            receipt = PurchaseReceipt(
                business_id=business.id,
                purchase_id=po.id,
                receipt_number=rec_num,
                received_date=rec_ts.astimezone(biz_tz).date(),
                received_by=manager_user.id,
                supplier_delivery_ref=f"DLV-{po_seq:04d}",
                notes="Verified against delivery challan",
                created_at=rec_ts,
            )
            session.add(receipt)
            await session.flush()
            for pi, rec_q, cost in po_items:
                session.add(
                    PurchaseReceiptItem(
                        receipt_id=receipt.id,
                        purchase_id=po.id,
                        purchase_item_id=pi.id,
                        product_id=pi.product_id,
                        received_quantity=rec_q,
                        actual_unit_cost=cost,
                        line_total=(Decimal(rec_q) * cost).quantize(Decimal("0.01")),
                        created_at=rec_ts,
                    )
                )
                _apply_movement(
                    session,
                    business_id=business.id,
                    product=products[pi.sku_snapshot],
                    movement_type=MovementType.PURCHASE_RECEIPT,
                    delta=rec_q,
                    unit_cost=cost,
                    reason=f"Purchase receipt {rec_num} ({po_num})",
                    actor_id=manager_user.id,
                    created_at=rec_ts,
                    reference_type="purchase_receipt",
                    reference_id=receipt.id,
                )
        return po

    await _create_po(
        "Himalayan Tech Distributors",
        PurchaseStatus.RECEIVED,
        35,
        [
            ("SW-ELEC-001", 15, 15, Decimal("750.00")),
            ("SW-ELEC-002", 20, 20, Decimal("220.00")),
        ],
    )
    await _create_po(
        "Kathmandu Paper & Craft",
        PurchaseStatus.PARTIALLY_RECEIVED,
        14,
        [
            ("SW-STAT-001", 30, 20, Decimal("420.00")),
            ("SW-STAT-002", 40, 25, Decimal("95.00")),
        ],
    )
    await _create_po(
        "Valley FMCG Wholesale",
        PurchaseStatus.PARTIALLY_RECEIVED,
        10,
        [
            ("SW-BEV-001", 25, 15, Decimal("180.00")),
            ("SW-BEV-002", 20, 10, Decimal("520.00")),
        ],
    )
    await _create_po(
        "Everest Homeware Co.",
        PurchaseStatus.ORDERED,
        4,
        [
            ("SW-HOME-001", 20, 0, Decimal("650.00")),
            ("SW-HOME-003", 15, 0, Decimal("210.00")),
        ],
    )
    await _create_po(
        "Himalayan Tech Distributors",
        PurchaseStatus.DRAFT,
        1,
        [("SW-ELEC-005", 20, 0, Decimal("1400.00"))],
    )
    await _create_po(
        "Kathmandu Paper & Craft",
        PurchaseStatus.CANCELLED,
        25,
        [("SW-STAT-003", 15, 0, Decimal("160.00"))],
    )

    biz_settings.next_purchase_seq = po_seq
    biz_settings.next_receipt_seq = rec_seq

    # Manual stock adjustments (2)
    _apply_movement(
        session,
        business_id=business.id,
        product=products["SW-STAT-001"],
        movement_type=MovementType.ADJUSTMENT_OUT,
        delta=-2,
        unit_cost=products["SW-STAT-001"].purchase_price,
        reason="Damaged reams removed during cycle count",
        actor_id=manager_user.id,
        created_at=now_utc - timedelta(days=12),
    )
    _apply_movement(
        session,
        business_id=business.id,
        product=products["SW-CARE-001"],
        movement_type=MovementType.ADJUSTMENT_IN,
        delta=3,
        unit_cost=products["SW-CARE-001"].purchase_price,
        reason="Found extra stock during shelf audit",
        actor_id=manager_user.id,
        created_at=now_utc - timedelta(days=8),
    )

    # 7. Sales, Payments, Returns & Refunds (24 sales over past 45 days)
    inv_seq = biz_settings.next_invoice_seq
    ret_seq = biz_settings.next_return_seq

    sale_plans = [
        (42, 0, "paid", PaymentMethod.CASH, [("SW-ELEC-001", 2), ("SW-ELEC-002", 4)]),
        (38, 1, "paid", PaymentMethod.BANK_TRANSFER, [("SW-STAT-001", 6), ("SW-STAT-002", 10)]),
        (34, 2, "paid", PaymentMethod.MOBILE_WALLET, [("SW-BEV-001", 8), ("SW-BEV-002", 5)]),
        (30, None, "paid", PaymentMethod.CASH, [("SW-HOME-001", 3), ("SW-CARE-001", 4)]),
        (28, 3, "partial", PaymentMethod.CARD, [("SW-ELEC-003", 3), ("SW-ACC-001", 2)]),
        (25, 0, "paid", PaymentMethod.MOBILE_WALLET, [("SW-ELEC-004", 3), ("SW-ELEC-002", 5)]),
        (22, 4, "paid", PaymentMethod.CASH, [("SW-HOME-002", 2), ("SW-CARE-001", 5)]),
        (20, 5, "unpaid", PaymentMethod.OTHER, [("SW-STAT-001", 8), ("SW-STAT-003", 5)]),
        (18, None, "paid", PaymentMethod.CASH, [("SW-BEV-003", 4), ("SW-BEV-001", 4)]),
        (16, 1, "paid", PaymentMethod.BANK_TRANSFER, [("SW-STAT-002", 12), ("SW-STAT-004", 3)]),
        (14, 3, "paid", PaymentMethod.CARD, [("SW-ELEC-005", 4), ("SW-ELEC-001", 3)]),
        (12, 2, "partial", PaymentMethod.MOBILE_WALLET, [("SW-BEV-002", 6), ("SW-BEV-001", 5)]),
        (10, 6, "paid", PaymentMethod.CASH, [("SW-ACC-002", 3), ("SW-ACC-001", 2)]),
        (8, None, "paid", PaymentMethod.MOBILE_WALLET, [("SW-HOME-003", 3), ("SW-HOME-001", 2)]),
        (6, 4, "paid", PaymentMethod.CARD, [("SW-ELEC-004", 2), ("SW-ELEC-003", 2)]),
        (5, 5, "partial", PaymentMethod.BANK_TRANSFER, [("SW-STAT-001", 5), ("SW-STAT-003", 4)]),
        (4, 7, "paid", PaymentMethod.CASH, [("SW-CARE-001", 6), ("SW-BEV-003", 2)]),
        (3, 0, "paid", PaymentMethod.MOBILE_WALLET, [("SW-ELEC-001", 4), ("SW-ACC-001", 3)]),
        (2, 6, "unpaid", PaymentMethod.CASH, [("SW-HOME-002", 2), ("SW-STAT-002", 6)]),
        (1, None, "paid", PaymentMethod.CASH, [("SW-ELEC-002", 6), ("SW-BEV-001", 3)]),
        (0, 7, "paid", PaymentMethod.MOBILE_WALLET, [("SW-STAT-003", 4), ("SW-CARE-001", 3)]),
    ]

    completed_sales: list[Sale] = []
    for days_ago, cust_idx, pay_mode, method, items_spec in sale_plans:
        sale_ts = now_utc - timedelta(days=days_ago, hours=3)
        inv_num = f"{biz_settings.invoice_prefix}-{biz_year}-{inv_seq:06d}"
        inv_seq += 1
        cust_id = customers[cust_idx].id if cust_idx is not None else walk_in.id

        subtotal = sum(
            (products[sku].selling_price * Decimal(qty) for sku, qty in items_spec),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        tax_rate = Decimal("13.00")
        tax_amount = (subtotal * tax_rate / Decimal("100.00")).quantize(Decimal("0.01"))
        grand_total = (subtotal + tax_amount).quantize(Decimal("0.01"))

        if pay_mode == "paid":
            amount_paid = grand_total
            pay_status = PaymentStatus.PAID
        elif pay_mode == "partial":
            amount_paid = (grand_total * Decimal("0.50")).quantize(Decimal("0.01"))
            pay_status = PaymentStatus.PARTIALLY_PAID
        else:
            amount_paid = Decimal("0.00")
            pay_status = PaymentStatus.UNPAID

        sale = Sale(
            business_id=business.id,
            customer_id=cust_id,
            invoice_number=inv_num,
            status=str(SaleStatus.COMPLETED),
            payment_status=str(pay_status),
            subtotal=subtotal,
            discount_amount=Decimal("0.00"),
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            grand_total=grand_total,
            amount_paid=amount_paid,
            amount_refunded=Decimal("0.00"),
            created_by=admin_user.id,
            completed_at=sale_ts,
            created_at=sale_ts,
        )
        session.add(sale)
        await session.flush()

        for sku, qty in items_spec:
            prod = products[sku]
            line_sub = (prod.selling_price * Decimal(qty)).quantize(Decimal("0.01"))
            line_tax = (line_sub * tax_rate / Decimal("100.00")).quantize(Decimal("0.01"))
            session.add(
                SaleItem(
                    sale_id=sale.id,
                    business_id=business.id,
                    product_id=prod.id,
                    product_name_snapshot=prod.name,
                    sku_snapshot=prod.sku,
                    quantity=qty,
                    unit_price=prod.selling_price,
                    unit_cost=prod.purchase_price,
                    discount_amount=Decimal("0.00"),
                    line_subtotal=line_sub,
                    line_total=(line_sub + line_tax).quantize(Decimal("0.01")),
                )
            )
            _apply_movement(
                session,
                business_id=business.id,
                product=prod,
                movement_type=MovementType.SALE,
                delta=-qty,
                unit_cost=prod.purchase_price,
                reason=f"Sale {inv_num}",
                actor_id=admin_user.id,
                created_at=sale_ts,
                reference_type="sale",
                reference_id=sale.id,
            )

        if amount_paid > 0:
            session.add(
                Payment(
                    business_id=business.id,
                    sale_id=sale.id,
                    amount=amount_paid,
                    payment_method=str(method),
                    recorded_by=admin_user.id,
                    paid_at=sale_ts,
                    notes="Demo POS payment",
                )
            )
        await session.flush()
        completed_sales.append(sale)

    # 2 Cancelled sales (with SALE + SALE_REVERSAL movements)
    for idx, days_ago in enumerate([15, 7], start=1):
        c_ts = now_utc - timedelta(days=days_ago)
        inv_num = f"{biz_settings.invoice_prefix}-{biz_year}-{inv_seq:06d}"
        inv_seq += 1
        prod = products["SW-ELEC-001"]
        c_sale = Sale(
            business_id=business.id,
            customer_id=customers[0].id,
            invoice_number=inv_num,
            status=str(SaleStatus.CANCELLED),
            payment_status=str(PaymentStatus.UNPAID),
            subtotal=prod.selling_price,
            discount_amount=Decimal("0.00"),
            tax_rate=Decimal("13.00"),
            tax_amount=(prod.selling_price * Decimal("0.13")).quantize(Decimal("0.01")),
            grand_total=(prod.selling_price * Decimal("1.13")).quantize(Decimal("0.01")),
            amount_paid=Decimal("0.00"),
            amount_refunded=Decimal("0.00"),
            created_by=admin_user.id,
            completed_at=c_ts,
            cancelled_at=c_ts + timedelta(hours=1),
            cancelled_by=manager_user.id,
            cancellation_reason=f"Demo customer cancelled order #{idx}",
            created_at=c_ts,
        )
        session.add(c_sale)
        await session.flush()
        _apply_movement(
            session,
            business_id=business.id,
            product=prod,
            movement_type=MovementType.SALE,
            delta=-1,
            unit_cost=prod.purchase_price,
            reason=f"Sale {inv_num}",
            actor_id=admin_user.id,
            created_at=c_ts,
            reference_type="sale",
            reference_id=c_sale.id,
        )
        _apply_movement(
            session,
            business_id=business.id,
            product=prod,
            movement_type=MovementType.SALE_REVERSAL,
            delta=1,
            unit_cost=prod.purchase_price,
            reason=f"Cancelled sale {inv_num}",
            actor_id=manager_user.id,
            created_at=c_ts + timedelta(hours=1),
            reference_type="sale",
            reference_id=c_sale.id,
        )

    # 1 Draft sale (no stock movement)
    draft_prod = products["SW-HOME-001"]
    session.add(
        Sale(
            business_id=business.id,
            customer_id=customers[1].id,
            status=str(SaleStatus.DRAFT),
            payment_status=str(PaymentStatus.UNPAID),
            subtotal=draft_prod.selling_price,
            discount_amount=Decimal("0.00"),
            tax_rate=Decimal("13.00"),
            tax_amount=(draft_prod.selling_price * Decimal("0.13")).quantize(Decimal("0.01")),
            grand_total=(draft_prod.selling_price * Decimal("1.13")).quantize(Decimal("0.01")),
            amount_paid=Decimal("0.00"),
            amount_refunded=Decimal("0.00"),
            created_by=admin_user.id,
            notes="Pending customer confirmation",
        )
    )

    # 2 Returns on completed sales (1 restock_eligible=True, 1 restock_eligible=False)
    for target_sale, restock in [(completed_sales[0], True), (completed_sales[2], False)]:
        sale_items = (
            (await session.execute(select(SaleItem).where(SaleItem.sale_id == target_sale.id)))
            .scalars()
            .all()
        )
        si = sale_items[0]
        unit_refund = (si.line_total / si.quantity).quantize(Decimal("0.01"))
        ret_num = f"RET-{biz_year}-{ret_seq:06d}"
        ret_seq += 1
        ret_ts = (target_sale.completed_at or now_utc) + timedelta(days=1)

        sale_ret = SaleReturn(
            business_id=business.id,
            sale_id=target_sale.id,
            customer_id=target_sale.customer_id,
            return_number=ret_num,
            status=str(ReturnStatus.ACCEPTED),
            reason="Demo item return" if restock else "Damaged packaging (non-restockable)",
            refund_amount=unit_refund,
            processed_by=manager_user.id,
            processed_at=ret_ts,
            created_at=ret_ts,
        )
        session.add(sale_ret)
        await session.flush()

        session.add(
            ReturnItem(
                return_id=sale_ret.id,
                sale_item_id=si.id,
                product_id=si.product_id,
                product_name_snapshot=si.product_name_snapshot,
                sku_snapshot=si.sku_snapshot,
                quantity_returned=1,
                unit_price_snapshot=si.unit_price,
                unit_cost_snapshot=si.unit_cost,
                refund_amount=unit_refund,
                restock_eligible=restock,
                reason=sale_ret.reason,
            )
        )
        session.add(
            Refund(
                business_id=business.id,
                sale_id=target_sale.id,
                return_id=sale_ret.id,
                amount=unit_refund,
                refund_method=str(PaymentMethod.CASH),
                status=str(RefundStatus.COMPLETED),
                recorded_by=manager_user.id,
                refunded_at=ret_ts,
                notes=f"Refund for {ret_num}",
            )
        )
        target_sale.status = str(SaleStatus.PARTIALLY_RETURNED)
        target_sale.amount_refunded = unit_refund
        target_sale.payment_status = str(PaymentStatus.PARTIALLY_REFUNDED)

        if restock:
            prod = products[si.sku_snapshot]
            _apply_movement(
                session,
                business_id=business.id,
                product=prod,
                movement_type=MovementType.SALE_RETURN,
                delta=1,
                unit_cost=si.unit_cost,
                reason=f"Customer return {ret_num}",
                actor_id=manager_user.id,
                created_at=ret_ts,
                reference_type="sale_return",
                reference_id=sale_ret.id,
            )

    biz_settings.next_invoice_seq = inv_seq
    biz_settings.next_return_seq = ret_seq

    # 8. Representative Audit Logs
    await record_audit_event(
        session,
        event_type="DEMO_DATASET_SEEDED",
        business_id=business.id,
        actor_id=admin_user.id,
        entity_type="business",
        entity_id=business.id,
        metadata={
            "products": len(products),
            "customers": len(customers),
            "sales": len(completed_sales),
        },
    )

    await _seed_supplier_finance_demo(
        session,
        business=business,
        biz_settings=biz_settings,
        admin_user=admin_user,
    )

    await session.flush()
    logger.info(
        "Demo dataset seeded: %d products, %d customers, %d completed sales, next_invoice_seq=%d",
        len(products),
        len(customers),
        len(completed_sales),
        biz_settings.next_invoice_seq,
    )
    return True


async def _seed_supplier_finance_demo(
    session: AsyncSession,
    *,
    business: Business,
    biz_settings: BusinessSetting,
    admin_user: User,
) -> bool:
    """Idempotently seed representative supplier payments, returns, credits, and statements."""
    existing_sp = int(
        (
            await session.execute(
                select(func.count(SupplierPayment.id)).where(
                    SupplierPayment.business_id == business.id
                )
            )
        ).scalar_one()
    )
    if existing_sp > 0:
        return False

    suppliers = {
        s.name: s
        for s in (
            await session.execute(select(Supplier).where(Supplier.business_id == business.id))
        )
        .scalars()
        .all()
    }
    products = {
        p.sku: p
        for p in (
            await session.execute(
                select(Product).where(
                    Product.business_id == business.id,
                    Product.status == "active",
                )
            )
        )
        .scalars()
        .all()
    }
    if len(suppliers) < 4 or len(products) < 4:
        return False

    now_utc = datetime.now(UTC)
    biz_tz = ZoneInfo(biz_settings.timezone)
    year = now_utc.astimezone(biz_tz).year
    po_seq = int(biz_settings.next_purchase_seq)
    grn_seq = int(biz_settings.next_receipt_seq)
    sp_seq = int(biz_settings.next_supplier_payment_seq)
    sr_seq = int(biz_settings.next_supplier_return_seq)

    def _create_po_and_receipt(
        supplier: Supplier,
        product: Product,
        qty: int,
        unit_cost: Decimal,
        days_ago: int,
        note: str,
    ) -> tuple[Purchase, PurchaseItem]:
        nonlocal po_seq, grn_seq
        po_num = f"PO-{year}-{po_seq:06d}"
        po_seq += 1
        grn_num = f"GRN-{year}-{grn_seq:06d}"
        grn_seq += 1
        ts = now_utc - timedelta(days=days_ago)
        d = ts.astimezone(biz_tz).date()
        total = (unit_cost * Decimal(qty)).quantize(Decimal("0.01"))

        po = Purchase(
            business_id=business.id,
            supplier_id=supplier.id,
            created_by=admin_user.id,
            ordered_by=admin_user.id,
            purchase_number=po_num,
            status=str(PurchaseStatus.RECEIVED),
            order_date=d,
            subtotal=total,
            grand_total=total,
            notes=f"[DEMO] {note}",
            ordered_at=ts,
            received_at=ts,
            created_at=ts,
            updated_at=ts,
        )
        session.add(po)
        return (
            po,
            PurchaseItem(
                purchase=po,
                business_id=business.id,
                product_id=product.id,
                product_name_snapshot=product.name,
                sku_snapshot=product.sku,
                ordered_quantity=qty,
                received_quantity=qty,
                unit_cost=unit_cost,
                line_subtotal=total,
                line_total=total,
            ),
            grn_num,
            d,
            ts,
            total,
        )

    prod_list = list(products.values())
    sup_everest = suppliers.get("Everest Homeware Co.") or next(iter(suppliers.values()))
    sup_ktm = suppliers.get("Kathmandu Paper & Craft") or next(iter(suppliers.values()))
    sup_fmcg = suppliers.get("Valley FMCG Wholesale") or next(iter(suppliers.values()))
    sup_tech = suppliers.get("Himalayan Tech Distributors") or next(iter(suppliers.values()))

    created_specs = [
        (sup_everest, prod_list[0], 10, Decimal("250.00"), 12, "Unpaid received PO"),
        (sup_ktm, prod_list[1], 12, Decimal("150.00"), 10, "Partially paid + pending return PO"),
        (sup_ktm, prod_list[1], 8, Decimal("150.00"), 8, "Fully paid PO"),
        (sup_fmcg, prod_list[2], 14, Decimal("200.00"), 9, "Confirmed & partial credit PO"),
        (sup_tech, prod_list[3], 10, Decimal("500.00"), 11, "Multi-event statement PO"),
    ]

    pos: list[tuple[Purchase, PurchaseItem, Decimal]] = []
    for sup, prod, qty, cost, days_ago, note in created_specs:
        po, po_item, grn_num, rec_date, ts, total = _create_po_and_receipt(
            sup, prod, qty, cost, days_ago, note
        )
        session.add(po_item)
        await session.flush()

        rec = PurchaseReceipt(
            business_id=business.id,
            purchase_id=po.id,
            receipt_number=grn_num,
            received_date=rec_date,
            received_by=admin_user.id,
            notes=f"[DEMO] Receipt for {po.purchase_number}",
            total_received_value=total,
            created_at=ts,
        )
        session.add(rec)
        await session.flush()
        session.add(
            PurchaseReceiptItem(
                receipt_id=rec.id,
                purchase_id=po.id,
                purchase_item_id=po_item.id,
                product_id=prod.id,
                received_quantity=qty,
                actual_unit_cost=cost,
                line_total=total,
                created_at=ts,
            )
        )
        _apply_movement(
            session,
            business_id=business.id,
            product=prod,
            movement_type=MovementType.PURCHASE_RECEIPT,
            delta=qty,
            unit_cost=cost,
            reason=f"[DEMO] Receipt {grn_num}",
            actor_id=admin_user.id,
            created_at=ts,
            reference_type="purchase_receipt",
            reference_id=rec.id,
        )
        pos.append((po, po_item, cost))

    # Kathmandu Paper & Craft: multi-PO payment (partial on PO1, full on PO2) + pending return
    po_ktm_1, poi_ktm_1, cost_ktm_1 = pos[1]
    po_ktm_2, _, _ = pos[2]
    p_ktm_ts = now_utc - timedelta(days=6)
    p_ktm = SupplierPayment(
        business_id=business.id,
        supplier_id=sup_ktm.id,
        payment_number=f"SP-{year}-{sp_seq:06d}",
        payment_date=p_ktm_ts.astimezone(biz_tz).date(),
        amount=Decimal("1800.00"),
        currency_code=biz_settings.currency_code,
        payment_method=str(SupplierPaymentMethod.BANK_TRANSFER),
        reference_number="DEMO-KTM-001",
        notes="[DEMO] Multi-purchase allocation",
        status=str(SupplierPaymentStatus.POSTED),
        created_by=admin_user.id,
        created_at=p_ktm_ts,
        updated_at=p_ktm_ts,
    )
    sp_seq += 1
    session.add(p_ktm)
    await session.flush()
    session.add_all(
        [
            SupplierPaymentAllocation(
                business_id=business.id,
                payment_id=p_ktm.id,
                purchase_id=po_ktm_1.id,
                allocated_amount=Decimal("600.00"),
                created_at=p_ktm_ts,
            ),
            SupplierPaymentAllocation(
                business_id=business.id,
                payment_id=p_ktm.id,
                purchase_id=po_ktm_2.id,
                allocated_amount=Decimal("1200.00"),
                created_at=p_ktm_ts,
            ),
        ]
    )

    sr_ktm_ts = now_utc - timedelta(days=5)
    sr_ktm = SupplierReturn(
        business_id=business.id,
        supplier_id=sup_ktm.id,
        purchase_id=po_ktm_1.id,
        return_number=f"SR-{year}-{sr_seq:06d}",
        status=str(SupplierReturnStatus.COMPLETED),
        credit_status=str(SupplierCreditStatus.PENDING_CONFIRMATION),
        return_date=sr_ktm_ts.astimezone(biz_tz).date(),
        expected_credit_amount=(cost_ktm_1 * Decimal(2)).quantize(Decimal("0.01")),
        accepted_credit_amount=Decimal("0.00"),
        notes="[DEMO] Awaiting supplier credit confirmation",
        created_by=admin_user.id,
        completed_by=admin_user.id,
        completed_at=sr_ktm_ts,
        created_at=sr_ktm_ts,
        updated_at=sr_ktm_ts,
    )
    sr_seq += 1
    session.add(sr_ktm)
    await session.flush()
    session.add(
        SupplierReturnItem(
            supplier_return_id=sr_ktm.id,
            business_id=business.id,
            purchase_item_id=poi_ktm_1.id,
            product_id=poi_ktm_1.product_id,
            product_name_snapshot=poi_ktm_1.product_name_snapshot,
            sku_snapshot=poi_ktm_1.sku_snapshot,
            quantity=2,
            unit_cost_snapshot=cost_ktm_1,
            line_credit_amount=(cost_ktm_1 * Decimal(2)).quantize(Decimal("0.01")),
            reason="[DEMO] Damaged packaging",
        )
    )
    _apply_movement(
        session,
        business_id=business.id,
        product=prod_list[1],
        movement_type=MovementType.SUPPLIER_RETURN,
        delta=-2,
        unit_cost=cost_ktm_1,
        reason=f"[DEMO] Supplier return {sr_ktm.return_number}",
        actor_id=admin_user.id,
        created_at=sr_ktm_ts,
        reference_type="supplier_return",
        reference_id=sr_ktm.id,
    )

    # Valley FMCG: confirmed credit + partially accepted credit
    po_fmcg, poi_fmcg, cost_fmcg = pos[3]
    for idx, (qty_ret, cred_status, acc_amt, reason_txt) in enumerate(
        [
            (2, SupplierCreditStatus.CONFIRMED, Decimal("400.00"), "Confirmed full credit"),
            (
                2,
                SupplierCreditStatus.PARTIALLY_ACCEPTED,
                Decimal("300.00"),
                "Restocking fee deducted",
            ),
        ]
    ):
        ts = now_utc - timedelta(days=4 - idx)
        sr = SupplierReturn(
            business_id=business.id,
            supplier_id=sup_fmcg.id,
            purchase_id=po_fmcg.id,
            return_number=f"SR-{year}-{sr_seq:06d}",
            status=str(SupplierReturnStatus.COMPLETED),
            credit_status=str(cred_status),
            return_date=ts.astimezone(biz_tz).date(),
            expected_credit_amount=(cost_fmcg * Decimal(qty_ret)).quantize(Decimal("0.01")),
            accepted_credit_amount=acc_amt,
            credit_reason=f"[DEMO] {reason_txt}",
            notes=f"[DEMO] {reason_txt}",
            created_by=admin_user.id,
            completed_by=admin_user.id,
            completed_at=ts,
            credit_confirmed_by=admin_user.id,
            credit_confirmed_at=ts,
            created_at=ts,
            updated_at=ts,
        )
        sr_seq += 1
        session.add(sr)
        await session.flush()
        session.add(
            SupplierReturnItem(
                supplier_return_id=sr.id,
                business_id=business.id,
                purchase_item_id=poi_fmcg.id,
                product_id=poi_fmcg.product_id,
                product_name_snapshot=poi_fmcg.product_name_snapshot,
                sku_snapshot=poi_fmcg.sku_snapshot,
                quantity=qty_ret,
                unit_cost_snapshot=cost_fmcg,
                line_credit_amount=(cost_fmcg * Decimal(qty_ret)).quantize(Decimal("0.01")),
                reason=f"[DEMO] {reason_txt}",
            )
        )
        _apply_movement(
            session,
            business_id=business.id,
            product=prod_list[2],
            movement_type=MovementType.SUPPLIER_RETURN,
            delta=-qty_ret,
            unit_cost=cost_fmcg,
            reason=f"[DEMO] Supplier return {sr.return_number}",
            actor_id=admin_user.id,
            created_at=ts,
            reference_type="supplier_return",
            reference_id=sr.id,
        )

    # Himalayan Tech Distributors: reversed + posted payment + confirmed credit (all 4 types)
    po_tech, poi_tech, cost_tech = pos[4]
    rev_ts = now_utc - timedelta(days=7)
    p_rev = SupplierPayment(
        business_id=business.id,
        supplier_id=sup_tech.id,
        payment_number=f"SP-{year}-{sp_seq:06d}",
        payment_date=rev_ts.astimezone(biz_tz).date(),
        amount=Decimal("2000.00"),
        currency_code=biz_settings.currency_code,
        payment_method=str(SupplierPaymentMethod.CHEQUE),
        reference_number="DEMO-CHQ-99",
        notes="[DEMO] Reversed cheque payment",
        status=str(SupplierPaymentStatus.REVERSED),
        created_by=admin_user.id,
        reversed_by=admin_user.id,
        reversed_at=rev_ts + timedelta(hours=3),
        reversal_reason="[DEMO] Cheque returned unpaid",
        created_at=rev_ts,
        updated_at=rev_ts,
    )
    sp_seq += 1
    session.add(p_rev)
    await session.flush()
    session.add(
        SupplierPaymentAllocation(
            business_id=business.id,
            payment_id=p_rev.id,
            purchase_id=po_tech.id,
            allocated_amount=Decimal("2000.00"),
            created_at=rev_ts,
        )
    )

    p_ok_ts = now_utc - timedelta(days=3)
    p_ok = SupplierPayment(
        business_id=business.id,
        supplier_id=sup_tech.id,
        payment_number=f"SP-{year}-{sp_seq:06d}",
        payment_date=p_ok_ts.astimezone(biz_tz).date(),
        amount=Decimal("2000.00"),
        currency_code=biz_settings.currency_code,
        payment_method=str(SupplierPaymentMethod.BANK_TRANSFER),
        reference_number="DEMO-TXN-88",
        notes="[DEMO] Replacement bank transfer",
        status=str(SupplierPaymentStatus.POSTED),
        created_by=admin_user.id,
        created_at=p_ok_ts,
        updated_at=p_ok_ts,
    )
    sp_seq += 1
    session.add(p_ok)
    await session.flush()
    session.add(
        SupplierPaymentAllocation(
            business_id=business.id,
            payment_id=p_ok.id,
            purchase_id=po_tech.id,
            allocated_amount=Decimal("2000.00"),
            created_at=p_ok_ts,
        )
    )

    sr_tech_ts = now_utc - timedelta(days=2)
    sr_tech = SupplierReturn(
        business_id=business.id,
        supplier_id=sup_tech.id,
        purchase_id=po_tech.id,
        return_number=f"SR-{year}-{sr_seq:06d}",
        status=str(SupplierReturnStatus.COMPLETED),
        credit_status=str(SupplierCreditStatus.CONFIRMED),
        return_date=sr_tech_ts.astimezone(biz_tz).date(),
        expected_credit_amount=cost_tech,
        accepted_credit_amount=cost_tech,
        credit_reason="[DEMO] Confirmed credit note",
        notes="[DEMO] Defective unit returned",
        created_by=admin_user.id,
        completed_by=admin_user.id,
        completed_at=sr_tech_ts,
        credit_confirmed_by=admin_user.id,
        credit_confirmed_at=sr_tech_ts,
        created_at=sr_tech_ts,
        updated_at=sr_tech_ts,
    )
    sr_seq += 1
    session.add(sr_tech)
    await session.flush()
    session.add(
        SupplierReturnItem(
            supplier_return_id=sr_tech.id,
            business_id=business.id,
            purchase_item_id=poi_tech.id,
            product_id=poi_tech.product_id,
            product_name_snapshot=poi_tech.product_name_snapshot,
            sku_snapshot=poi_tech.sku_snapshot,
            quantity=1,
            unit_cost_snapshot=cost_tech,
            line_credit_amount=cost_tech,
            reason="[DEMO] Defective unit",
        )
    )
    _apply_movement(
        session,
        business_id=business.id,
        product=prod_list[3],
        movement_type=MovementType.SUPPLIER_RETURN,
        delta=-1,
        unit_cost=cost_tech,
        reason=f"[DEMO] Supplier return {sr_tech.return_number}",
        actor_id=admin_user.id,
        created_at=sr_tech_ts,
        reference_type="supplier_return",
        reference_id=sr_tech.id,
    )

    biz_settings.next_purchase_seq = po_seq
    biz_settings.next_receipt_seq = grn_seq
    biz_settings.next_supplier_payment_seq = sp_seq
    biz_settings.next_supplier_return_seq = sr_seq
    return True


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    session_factory = get_session_factory()
    try:
        async with session_factory() as session, session.begin():
            seeded = await seed_demo_data(session)
        if seeded:
            print("Demo data seeded successfully.")
            print(f"Admin:   {settings.DEV_SEED_ADMIN_EMAIL}")
            print("Manager: manager1@example.com / manager2@example.com")
            print("Staff:   staff1@example.com / staff2@example.com")
        else:
            print("Demo data already present; no duplicate records created.")
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
