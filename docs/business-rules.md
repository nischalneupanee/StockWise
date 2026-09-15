# StockWise — Critical Business Rules & Workflows

This document codifies the 13 non-negotiable business invariants and how StockWise enforces them at the database and service layers.

---

## 1. Core Invariants

1. **Unique SKU per Business:** Enforced via `UNIQUE(business_id, sku)` in PostgreSQL (normalized uppercase/trimmed in service layer).
2. **No Negative Inventory:** `products.current_stock` has `CHECK (current_stock >= 0)` at the database level and explicit validation in services.
3. **Atomic Sale Deduction:** Sales execute inside a single PostgreSQL transaction. All involved `products` rows are locked via `SELECT ... FOR UPDATE` **ordered by `product.id ASC`** (deadlock prevention). If any item has insufficient stock, the entire transaction rolls back with `409 Conflict`.
4. **Exactly-Once Purchase Receiving:** `purchase_receipts.idempotency_key` is `UNIQUE`, and `purchase_items` enforces `CHECK (quantity_received <= quantity_ordered)`. Repeated receipt requests return the stored response without incrementing stock again.
5. **Cancellation Reversal:**
   - Cancelling a `completed` sale atomically restores `products.current_stock` for each `sale_item`, creates `sale_cancel` `InventoryMovement` records, and updates `sale.status = 'cancelled'`.
   - Cancelling a `draft` or `ordered` purchase updates `purchase.status = 'cancelled'` with no inventory change. Purchases with received items cannot be bulk-cancelled.
6. **Conditional Return Restocking:** `ReturnItem.restock_eligible` (`bool`) determines inventory impact. Only when `restock_eligible == True` (e.g., `condition == 'good'`) does the return increment `current_stock` and create a `sale_return` `InventoryMovement`. Damaged/expired returns record the refund without inflating sellable stock.
7. **Mandatory Movement Ledger:** No service or endpoint may modify `products.current_stock` without inserting a corresponding `InventoryMovement` record in the same transaction.
8. **Decimal Monetary Arithmetic:** All financial calculations use Python `decimal.Decimal` (`ROUND_HALF_UP` to 2 decimal places) and PostgreSQL `NUMERIC(14, 2)`.
9. **Unique Sequential Invoice Numbers:** Generated inside the sale transaction by locking the single `business_settings` row (`SELECT ... FOR UPDATE`), reading `next_invoice_seq`, formatting `{invoice_prefix}-{YYYY}-{seq:06d}`, and incrementing `next_invoice_seq`.
10. **Business & Permission Scoping:** Every query filters by the authenticated user's `business_id`, and every endpoint enforces RBAC via backend dependencies.
11. **Auditability:** Creating/updating employees, changing roles/status, updating settings, adjusting stock, cancelling sales/purchases, and processing returns emit an `AuditLog` record.
12. **Idempotency:** `POST /sales`, `POST /purchases/{id}/receive`, and `POST /returns` require `Idempotency-Key` headers stored in `idempotency_keys`.
13. **Failure Atomicity:** Exceptions anywhere in a multi-step service roll back the entire SQLAlchemy transaction; Celery notifications are dispatched only *after* transaction commit.
14. **Transition-Based Stock Alerts & Durable Outbox:** Stock condition transitions (`NORMAL`, `LOW_STOCK`, `OUT_OF_STOCK`) are tracked per product in `product_alert_states` using `Product.min_stock_threshold` (new products inherit `BusinessSetting.default_low_stock_threshold` when omitted and allow per-product override; archived products are excluded). Outbound alert emails are persisted in `notification_email_outbox` in the same transaction as `Notification`, dispatched post-commit, and recovered on worker startup or 30s Celery Beat sweeps via `FOR UPDATE SKIP LOCKED` with bounded retries (`max_attempts=5`). Notifications target active `admin` and `manager` users only.
15. **Operational Supplier Payables & Returns:** Only received goods (`PurchaseReceipt`) create supplier payable liability; `DRAFT`, `CANCELLED`, and unreceived PO quantities are excluded. Payment allocations must sum to payment amount, belong to the same supplier/business, and never exceed a purchase's `outstanding_payable` (enforced with ascending `Purchase.id` `FOR UPDATE` locks). Payments are immutable and reversed via `REVERSED` status + audit trail. Supplier returns cannot exceed `received_quantity - completed_returned_quantity` or `Product.current_stock`, deduct stock via `InventoryService` (`SUPPLIER_RETURN`), and reduce payable balance only after explicit `CONFIRMED` or `PARTIALLY_ACCEPTED` credit decision — which also locks the `Purchase` and rejects `accepted_credit_amount > outstanding_payable` (`409 CREDIT_EXCEEDS_ELIGIBLE_LIABILITY`).
16. **Inventory Planning & Global Lock Hierarchy:** Replenishment uses observed historical net demand (`SaleItem` minus accepted `ReturnItem`, excluding `DRAFT`/`CANCELLED` sales), lead-time precedence (`Product` -> `Supplier` -> `BusinessSetting`, fallback `7d`), and explicit health precedence (`OUT_OF_STOCK` -> `INSUFFICIENT_DATA` -> `CRITICAL` -> `REORDER_REQUIRED` -> `OVERSTOCKED` -> `HEALTHY`). Draft POs created from planning never auto-order or mutate stock. Global row-lock order across modules: `Supplier / SupplierReturn / SupplierPayment -> Purchase (id ASC) -> Product (id ASC) -> BusinessSetting`, preventing circular deadlocks.

---

## 2. Critical Workflow Sequences

### 2.1 Concurrent Sale Creation Flow

```mermaid
sequenceDiagram
    participant C as Client (POS)
    participant API as FastAPI / SalesService
    participant DB as PostgreSQL

    C->>API: POST /sales (Idempotency-Key)
    API->>DB: BEGIN TRANSACTION
    API->>DB: Check idempotency_keys
    alt Key already exists
        DB-->>API: Return cached response
        API-->>C: 200/201 Cached Response
    else New request
        API->>DB: SELECT products ORDER BY id FOR UPDATE
        alt Insufficient stock on any item
            API->>DB: ROLLBACK
            API-->>C: 409 Conflict (INSUFFICIENT_STOCK)
        else Stock available
            API->>DB: Lock business_settings & increment next_invoice_seq
            API->>DB: Insert Sale, SaleItems (snapshot unit_cost), Payment
            API->>DB: Decrement products.current_stock & insert InventoryMovements
            API->>DB: Insert idempotency_keys record
            API->>DB: COMMIT
            API-->>Celery: Enqueue low-stock check (post-commit)
            API-->>C: 201 Created (Invoice)
        end
    end
```

### 2.2 Purchase Receiving Flow
1. Validate `Idempotency-Key` against `idempotency_keys` / `purchase_receipts`.
2. Lock `Purchase` and `PurchaseItem` rows (`FOR UPDATE`). Verify status is `ordered` or `partially_received`.
3. For each received item, verify `0 < receive_qty <= (quantity_ordered - quantity_received)`.
4. Lock `Product` rows (`ORDER BY id FOR UPDATE`), increment `current_stock`, insert `InventoryMovement` (`purchase_receive`).
5. Create `PurchaseReceipt` and `PurchaseReceiptItem` records, update `PurchaseItem.quantity_received`, and set `Purchase.status` to `partially_received` or `received`.
6. Commit transaction and enqueue `purchase_received` notification.
