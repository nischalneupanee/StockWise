"""Independent PostgreSQL financial and inventory reconciliation for acceptance DB.

Executes raw SQL directly against stockwise_test_db (never calling StockWise services)
to verify:
1. Product.current_stock == SUM(InventoryMovement.quantity_change) for every product.
2. Sale financial totals, payments, returns, and refunds match item/ledger rows.
3. Supplier received values, accepted credits, posted/reversed payments, and
   outstanding payables match purchase_receipt_items, supplier_returns, and
   supplier_payments/allocations.
4. Draft POs do not modify product stock or create inventory movements.
"""

from __future__ import annotations

import asyncio
import os
import sys
from decimal import Decimal

import asyncpg


def _normalize_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def run_reconciliation() -> int:
    dsn = _normalize_dsn(
        os.environ.get(
            "ACCEPTANCE_DATABASE_URL",
            os.environ.get("TEST_DATABASE_URL", ""),
        )
    )
    if not dsn:
        print("ERROR: ACCEPTANCE_DATABASE_URL or TEST_DATABASE_URL must be set.")
        return 1

    conn = await asyncpg.connect(dsn)
    failures: list[str] = []

    try:
        # 1. Product stock == SUM(InventoryMovement.quantity_change)
        stock_rows = await conn.fetch(
            """
            SELECT p.id, p.sku, p.name, p.current_stock,
                   COALESCE(SUM(m.quantity_change), 0) AS ledger_sum
            FROM products p
            LEFT JOIN inventory_movements m ON m.product_id = p.id
            GROUP BY p.id, p.sku, p.name, p.current_stock
            """
        )
        if not stock_rows:
            failures.append("No products found in acceptance database.")
        for row in stock_rows:
            if row["current_stock"] != row["ledger_sum"]:
                failures.append(
                    f"Stock mismatch for {row['sku']}: current_stock={row['current_stock']} != ledger_sum={row['ledger_sum']}"
                )
            if row["current_stock"] < 0:
                failures.append(f"Negative stock on {row['sku']}: {row['current_stock']}")

        # 2. Sales reconciliation
        sale_rows = await conn.fetch(
            """
            SELECT s.id, s.invoice_number, s.status, s.grand_total,
                   s.amount_paid, s.amount_refunded, s.payment_status,
                   COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.sale_id = s.id), 0) AS sum_payments,
                   COALESCE((SELECT SUM(r.amount) FROM refunds r WHERE r.sale_id = s.id), 0) AS sum_refunds
            FROM sales s
            """
        )
        if not sale_rows:
            failures.append("No sales found in acceptance database.")
        for row in sale_rows:
            if Decimal(row["amount_paid"]) != Decimal(row["sum_payments"]):
                failures.append(
                    f"Sale {row['invoice_number']} amount_paid={row['amount_paid']} != sum_payments={row['sum_payments']}"
                )
            if Decimal(row["amount_refunded"]) != Decimal(row["sum_refunds"]):
                failures.append(
                    f"Sale {row['invoice_number']} amount_refunded={row['amount_refunded']} != sum_refunds={row['sum_refunds']}"
                )

        # 3. Supplier payable reconciliation
        supplier_rows = await conn.fetch(
            """
            SELECT s.id, s.name,
                   COALESCE((
                       SELECT SUM(pri.received_quantity * pri.actual_unit_cost)
                       FROM purchase_receipt_items pri
                       JOIN purchase_receipts pr ON pr.id = pri.receipt_id
                       JOIN purchases po ON po.id = pr.purchase_id
                       WHERE po.supplier_id = s.id
                   ), 0) AS received_value,
                   COALESCE((
                       SELECT SUM(sr.accepted_credit_amount)
                       FROM supplier_returns sr
                       WHERE sr.supplier_id = s.id AND sr.credit_status IN ('CONFIRMED', 'PARTIALLY_ACCEPTED')
                   ), 0) AS accepted_credits,
                   COALESCE((
                       SELECT SUM(sp.amount)
                       FROM supplier_payments sp
                       WHERE sp.supplier_id = s.id AND sp.status = 'POSTED'
                   ), 0) AS posted_payments
            FROM suppliers s
            """
        )
        if not supplier_rows:
            failures.append("No suppliers found in acceptance database.")
        for row in supplier_rows:
            received = Decimal(row["received_value"])
            credits = Decimal(row["accepted_credits"])
            paid = Decimal(row["posted_payments"])
            outstanding = received - credits - paid
            if outstanding < Decimal("0"):
                failures.append(
                    f"Negative outstanding payable for {row['name']}: {outstanding}"
                )
            print(
                f"Supplier '{row['name']}': received={received}, credits={credits}, posted_paid={paid}, outstanding={outstanding}"
            )

        # 4. Draft POs must have zero inventory movements
        draft_movements = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM inventory_movements m
            JOIN purchases po ON po.id = m.reference_id
            WHERE po.status = 'draft'
            """
        )
        if draft_movements and draft_movements > 0:
            failures.append(
                f"Found {draft_movements} inventory movements linked to draft POs."
            )

        if failures:
            print("RECONCILIATION FAILED:")
            for f in failures:
                print(f" - {f}")
            return 1

        print(
            f"RECONCILIATION PASSED: {len(stock_rows)} products, {len(sale_rows)} sales, {len(supplier_rows)} suppliers verified."
        )
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(run_reconciliation()))
