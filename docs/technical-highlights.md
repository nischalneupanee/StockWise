# StockWise — Technical Highlights for Engineering Interviews

This guide summarizes the core architectural and engineering decisions in StockWise, written to explain the problem, implementation, benefits, and trade-offs of each choice.

---

## 1. Modular Monolith Architecture

- **Problem:** Small-business ERP/inventory systems have tightly coupled transactions (a single POS checkout touches `sales`, `sale_items`, `payments`, `products`, `inventory_movements`, `audit_logs`, and `notifications`). Splitting these into separate microservices early introduces distributed transaction headaches (2PC/sagas), network latency, and operational overhead.
- **Implementation:** StockWise is organized as a layered modular monolith under `backend/app/` (`endpoints/` → `services/` → `repositories/` → `models/`), with clear domain services (`sales_service`, `purchase_service`, `inventory_service`, `supplier_finance_service`, `notification_service`, `inventory_planning_service`).
- **Why It Is Useful:** Multi-table operations commit atomically in a single PostgreSQL ACID transaction, domain boundaries remain clean, and local deployment requires only Docker Compose.
- **Limitation / Trade-off:** All backend modules scale together as one FastAPI process; if reporting or POS traffic ever needed independent scaling, read-heavy analytics could later be extracted to a read replica.

## 2. PostgreSQL Transactions & Row-Level Locking for Inventory

- **Problem:** Under concurrent POS checkouts or simultaneous purchase receipts, naive read-modify-write logic (`stock = stock - qty`) causes lost updates and overselling (negative inventory).
- **Implementation:** `InventoryService` locks target `Product` rows with PostgreSQL `SELECT ... FOR UPDATE` inside the active transaction. When an operation touches multiple products (e.g., a multi-item POS cart or goods receipt), product IDs are sorted in ascending order before locking.
- **Why It Is Useful:** Serializes concurrent mutations on the same SKU without locking the entire table, prevents negative stock, and eliminates lock-order deadlocks between concurrent transactions.
- **Limitation / Trade-off:** High contention on a single hot SKU serializes transactions for that row, though this is appropriate for correctness-critical inventory counts.

## 3. Idempotency Keys for Retry-Safe Mutations

- **Problem:** Network timeouts or double-clicks on "Complete Sale", "Confirm Receipt", or "Confirm Payment" can cause clients to retry the same mutating `POST` request, creating duplicate invoices or double stock deductions.
- **Implementation:** Mutating endpoints accept an `Idempotency-Key` header stored in `idempotency_records` (unique per `business_id`, `endpoint`, and key, along with a request payload hash). Replaying the same key with the same payload returns the stored response; reusing the key with a different payload is rejected.
- **Why It Is Useful:** Makes financial and inventory mutations safe to retry from the React frontend (`newIdempotencyKey()`) without side effects.
- **Limitation / Trade-off:** Requires clients to generate a fresh key per distinct user intent and periodically prune old idempotency records if tables grow large.

## 4. Immutable Inventory Movement Ledger

- **Problem:** Storing only `Product.current_stock` as a mutable integer leaves no audit trail when discrepancies occur—making it impossible to tell *why* stock changed or whether a bug corrupted quantities.
- **Implementation:** Every stock change must go through `InventoryService`, which atomically updates `Product.current_stock` and appends an immutable `InventoryMovement` row (`movement_type`, `previous_quantity`, `quantity_change`, `new_quantity`, `unit_cost_snapshot`, `reference_type`, `reference_id`, `actor_id`).
- **Why It Is Useful:** Provides complete traceability from initial opening stock through purchases, adjustments, sales, and returns, enabling independent ledger reconciliation (`current_stock == SUM(quantity_change)`).
- **Limitation / Trade-off:** The ledger table grows append-only over time and requires indexed pagination (`product_id`, `created_at`) for UI history views.

## 5. Historical Transaction Snapshots

- **Problem:** If an invoice or report joins live `Product.selling_price`, `Product.purchase_price`, or `Product.name`, updating a product's price or name later retroactively alters past invoices and historical gross-profit reports.
- **Implementation:** `SaleItem`, `PurchaseItem`, `PurchaseReceiptItem`, `ReturnItem`, and `SupplierReturnItem` store snapshot columns (`product_name_snapshot`, `sku_snapshot`, `unit_price`, `unit_cost` / `unit_cost_snapshot`) captured at transaction time.
- **Why It Is Useful:** Preserves accounting and invoice accuracy across price changes, product renames, and product/customer archival.
- **Limitation / Trade-off:** Snapshot columns slightly denormalize product metadata, so historical line items intentionally reflect point-in-time values rather than current catalog edits.

## 6. Supplier Balances, Credits & Chronological Statements

- **Problem:** Computing supplier payables solely from PO totals fails when orders are partially received, goods are returned for supplier credit, or payments are later reversed (e.g., bounced cheque).
- **Implementation:** Supplier liability is derived from actual `PurchaseReceiptItem` received values (`received_quantity * actual_unit_cost`), reduced only by explicitly confirmed/partially accepted `SupplierReturn` credits and `POSTED` `SupplierPayment` allocations (`REVERSED` payments remain in history without reducing payable). Concurrency guards lock relevant purchase/supplier rows to reject over-payment or over-credit (`409 Conflict`).
- **Why It Is Useful:** Prevents silent negative payables, keeps reversals auditable without deleting records, and powers deterministic chronological CSV/PDF supplier statements.
- **Limitation / Trade-off:** Designed as an operational supplier payable ledger rather than a full double-entry general ledger with multi-currency FX revaluation.

## 7. JWT Access Tokens + HttpOnly Refresh-Token Rotation

- **Problem:** Storing JWTs in `localStorage` exposes them to XSS; long-lived stateless JWTs cannot be revoked immediately; concurrent API calls expiring at the same moment can trigger race conditions during token refresh.
- **Implementation:** Short-lived JWT access tokens (15 min default, with `jti` checked against Redis blacklist on logout) live strictly in React memory. Long-lived opaque refresh tokens are stored SHA-256 hashed in PostgreSQL (`refresh_tokens`) and sent via `HttpOnly` cookies. Refreshing rotates the token (single-use); presenting a previously rotated token triggers reuse detection and revokes the token family. The frontend Axios interceptor uses single-flight promise sharing so concurrent `401` responses trigger only one `/auth/refresh` call. Cookie endpoints (`/auth/refresh`, `/auth/logout`) also enforce `Origin`/`Referer` checks and a double-submit `X-CSRF-Token` header.
- **Why It Is Useful:** Balances XSS resistance (no `localStorage` tokens), CSRF protection, immediate logout revocation, and seamless UX across page reloads.
- **Limitation / Trade-off:** Requires `BACKEND_CORS_ORIGINS` and `FRONTEND_BASE_URL` to be configured accurately when deploying across different origins.

## 8. Authoritative Backend RBAC vs. Frontend Navigation Visibility

- **Problem:** Hiding sidebar links or buttons in React is only a UX convenience—a user with a valid token can still call restricted API endpoints directly.
- **Implementation:** The React frontend hides restricted navigation items and wraps routes with `RoleGuard` (`Access Denied` fallback), while every FastAPI endpoint independently enforces role permissions (`admin`, `manager`, `staff`) via `require_permission(...)` dependencies in `app/core/rbac.py`.
- **Why It Is Useful:** Guarantees that `staff` cannot access purchasing, supplier finance, planning, or employee management endpoints even via direct `curl` or modified client state.
- **Limitation / Trade-off:** Permission mappings are defined statically per role in code rather than per-user dynamic permission overrides.

## 9. Celery & Transactional Notification Outbox

- **Problem:** Firing a Celery email task directly inside a request or relying solely on an in-memory SQLAlchemy `after_commit` hook risks lost emails if Redis is temporarily unreachable or the backend restarts right after committing to PostgreSQL.
- **Implementation:** `NotificationService` persists both in-app `Notification` rows and `NotificationEmailOutbox` rows in the same PostgreSQL transaction as the stock change. Post-commit hooks enqueue `stockwise.send_notification_email`, while a `worker_ready` sweep and a 30-second Celery Beat task (`stockwise.recover_email_outbox`) claim pending/retryable outbox rows using PostgreSQL `FOR UPDATE SKIP LOCKED` with bounded retries (`max_attempts=5`).
- **Why It Is Useful:** Guarantees in-app alerts are always visible immediately, recovers missed broker dispatches after outages, and avoids duplicate sends across concurrent workers.
- **Limitation / Trade-off:** Provides at-least-once email delivery (not strict distributed exactly-once), and assumes a single Celery Beat scheduler instance in the current Compose setup.

## 10. Independent Database Reconciliation

- **Problem:** Testing an application only through its own service layer or API endpoints can miss subtle bugs if both the endpoint and the test helper share the same flawed assumption.
- **Implementation:** Alongside `pytest` integration tests, `backend/scripts/reconcile_acceptance_db.py` connects directly to PostgreSQL via `asyncpg` and executes independent raw SQL checks after browser acceptance runs—verifying `products.current_stock == SUM(inventory_movements.quantity_change)`, `sales.amount_paid == SUM(payments.amount)`, `sales.amount_refunded == SUM(refunds.amount)`, supplier payable balances, and zero inventory movements on `DRAFT` POs.
- **Why It Is Useful:** Acts as an external accounting/inventory invariant check independent of application ORM code.
- **Limitation / Trade-off:** Covers structural/accounting invariants rather than UI layout or browser state.

## 11. Real Browser Playwright Acceptance Testing

- **Problem:** Mocked Vitest component tests and backend HTTPX tests do not catch real integration issues such as `Select` ref-forwarding bugs, CORS preflight rejections, cookie/CSRF header mismatches, or modal/table selector regressions.
- **Implementation:** `frontend/e2e/stockwise.e2e.spec.ts` (smoke) and `frontend/e2e/acceptance.e2e.spec.ts` (full business lifecycle Scenarios A–G) drive headless Chromium against live Vite + FastAPI + PostgreSQL + Redis, asserting zero `console.error`, zero `pageerror`, and zero HTTP `5xx` responses, plus real CSV/PDF downloads.
- **Why It Is Useful:** Caught real defects during acceptance testing (a missing `React.forwardRef` on the `Select` UI component and a missing `from_attributes=True` on `RefundResponse`) that unit tests with mocks had not surfaced.
- **Limitation / Trade-off:** Requires running backend/database services and takes longer than unit tests, so it complements rather than replaces fast `pytest` and `vitest` suites.
