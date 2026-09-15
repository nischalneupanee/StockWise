# StockWise — Testing Strategy

## 1. Testing Pyramid & Tooling

| Layer | Tools | Scope |
| :--- | :--- | :--- |
| **Backend Unit Tests** | `pytest` | Pure service logic, `Decimal` monetary math, tax/discount calculations, SKU normalization, JWT/Argon2 helpers. |
| **Backend Integration Tests** | `pytest`, `httpx.AsyncClient` / `TestClient`, PostgreSQL test DB | Full API + Service + Repository + PostgreSQL transactions, constraints, RBAC enforcement, Alembic migrations. |
| **Concurrency & Idempotency Tests** | `pytest` + `asyncio.gather` / threads | Concurrent sales competing for limited stock; duplicate `Idempotency-Key` submissions on sales & purchase receipts. |
| **Frontend Tests** | `vitest`, React Testing Library | Form validation (Zod), permission guards, currency/date formatters, key UI component states. |
| **Static Analysis & Linting** | `ruff`, `mypy` (backend); `eslint`, `tsc --noEmit` (frontend) | Enforced locally and in GitHub Actions CI. |

---

## 2. Critical Test Scenarios (Mandatory Coverage)

- **Implemented & Verified (Phase 6 — 45 tests passing):**
  - Unit (`test_config.py`, `test_rbac.py`, `test_security.py`, `test_date_and_exports.py`): 16 tests.
  - Integration (`test_health_and_db.py`, `test_models_and_auth_deps.py`, `test_auth_flows.py`, `test_employees_settings_audit.py`, `test_categories_and_suppliers.py`, `test_products.py`, `test_inventory_and_concurrency.py`, `test_purchases_and_receiving.py`, `test_sales_payments_returns.py`, `test_dashboard_and_reports.py`): 29 tests covering dashboard KPIs, timezone date ranges, sales/inventory/purchases/products/customers reports, CSV formula-injection sanitization, PDF exports, and RBAC.
- **Implemented & Verified (Phase 7 — Frontend Vitest Suite — 5 files, 7 tests passing):**
  - `frontend/src/test/auth.test.tsx`: Login form validation/submission, unauthenticated redirect to `/login`, and RBAC `Access Denied` guard.
  - `frontend/src/test/newSale.test.tsx`: POS cart addition, tax/total calculation, and atomic `createDraft` + `complete` checkout.
  - `frontend/src/test/purchaseDetail.test.tsx`: Purchase detail loading and partial goods receipt submission.
  - `frontend/src/test/inventory.test.tsx`: Inventory two-step stock adjustment review and submission.
  - `frontend/src/test/reports.test.tsx`: Sales report KPI rendering and CSV export download trigger.
  - `frontend/src/test/session.test.tsx`: Single-flight refresh deduplication and `X-CSRF-Token` cookie-to-header integration.
- **Implemented & Verified (Customer Management — 56 Backend Tests, 10 Frontend Tests Passing):**
  - `backend/tests/integration/test_customers.py`: Customer CRUD, normalized email/phone duplicate conflicts (`409`), search/pagination, `Walk-in Customer` archival/rename protection, cross-business isolation (`404`), archived customer rejection on new sales & draft completion, historical purchase statistics after returns/refunds, and Staff RBAC enforcement (`403`).
  - `frontend/src/test/customers.test.tsx`: Customer directory rendering, create form submission, `CustomerDetailPage` financial stats rendering for Admin/Manager, and financial stats hiding for Staff.
  - `backend/tests/integration/test_security_hardening.py`: Security headers, CSRF validation (missing/mismatched token, invalid `Origin`/`Referer`, valid flow), Redis login & forgot-password rate limiting (`429`), SMTP password reset dispatch & failure (`503`), and production `Settings` validation.
  - `backend/tests/unit/test_celery_and_email.py`: Celery task registration (`stockwise.send_email`), `acks_late`/retry configuration, `CELERY_ENABLED=true` task dispatch, `503` on broker failure, and safe failure logging without leaking reset tokens.
- **Implemented & Verified (Notification Reliability Hardening — 63 Backend Tests, 12 Frontend Tests Passing):**
  - `backend/tests/integration/test_notifications.py`: Transition-based alerting (`NORMAL -> LOW_STOCK -> OUT_OF_STOCK -> LOW_STOCK -> STOCK_RECOVERED -> LOW_STOCK`), duplicate suppression, Staff RBAC (`403` on list, unread-count, read-all, reconcile), recipient & cross-business isolation (`404`), transactional outbox recovery after broker failure and stale `PROCESSING` locks, transient SMTP backoff & retry, permanent SMTP failure (`FAILED` after `max_attempts`, in-app preserved), idempotent `SENT` guards, `BusinessSetting.default_low_stock_threshold` inheritance/override, and archived product exclusion.
  - `frontend/src/test/notifications.test.tsx`: `NotificationBell` `99+` badge cap, dropdown actions, Staff visibility hiding, and `NotificationsPage` filtering/mark-read workflow.
- **Implemented & Verified (Supplier Finance Integrity & Exports — 67 Backend Tests, 14 Frontend Tests Passing):**
  - `backend/tests/integration/test_supplier_finance.py`: Supplier payment allocation across multiple purchases, over-allocation/mismatch rejection (`409`), idempotency, payment reversal & balance restoration, chronological statement reconciliation with deterministic ordering, over-credit rejection after payment (`409 CREDIT_EXCEEDS_ELIGIBLE_LIABILITY`), CSV (formula-injection protected) & landscape A4 PDF statement exports (including empty-range PDF), Staff RBAC (`403`), cross-business isolation (`404`), and overpayment concurrency guard.
  - `frontend/src/test/supplierFinance.test.tsx`: `SupplierDetailPage` KPI rendering, statement tab, CSV/PDF export actions, and allocated payment submission; `PurchaseDetailPage` financial summary badge and supplier return completion.
- **Implemented & Verified (Inventory Planning & Replenishment — 69 Backend Tests, 15 Frontend Tests Passing):**
  - `backend/tests/integration/test_inventory_planning.py`: Demand calculation (excluding cancelled sales), `OUT_OF_STOCK`/`CRITICAL`/`OVERSTOCKED`/`INSUFFICIENT_DATA` health precedence, lead-time & safety-stock overrides, Pareto ABC classification (`A`/`B`/`C`), slow-moving/never-sold valuation, formula-safe CSV export, supplier-grouped `DRAFT` PO creation without stock changes, Staff `403`, and cross-business `404`.
  - `frontend/src/test/inventoryPlanning.test.tsx`: `InventoryPlanningPage` KPI rendering, calculation explanation modal, CSV export action, and supplier-grouped draft PO creation.
- **Implemented & Verified (Playwright Real Browser E2E — Smoke + Business Acceptance):**
  - `frontend/e2e/stockwise.e2e.spec.ts`: Full Admin walkthrough against live Vite + FastAPI + PostgreSQL (unauthenticated redirect, login, silent cookie refresh on reload, Products, Categories, Inventory, Purchases, Suppliers, Supplier Detail Statement + CSV/PDF downloads, Sales, Customers, Reports, Inventory Planning + Explain modal + Demand/ABC charts, Notifications, logout, zero 5xx/JS console errors) plus Manager and Staff RBAC navigation & route-guard verification.
  - `frontend/e2e/acceptance.e2e.spec.ts`: Isolated end-to-end business workflow acceptance suite (`npm run test:e2e:acceptance` with `ACCEPTANCE_E2E=1` against `stockwise_test_db` on backend `:8002` and Vite `:5174`) covering initial business registration, NPR/timezone verification, employee creation, categories/products/opening stock/adjustments, supplier POs + partial/full receiving, supplier returns + credit decisions + payments + reversals + CSV/PDF statements, POS multi-payment sales + PDF invoices + returns + refunds, inventory planning + draft PO generation, notifications, reports exports, and Manager/Staff RBAC enforcement.
  - `backend/scripts/reconcile_acceptance_db.py`: Independent raw-SQL PostgreSQL reconciliation verifying `Product.current_stock == SUM(InventoryMovement.quantity_change)`, sale payment/refund totals, supplier payable balances, and zero stock mutations from draft POs.

### 2.1 Authentication & RBAC
- Initial business registration succeeds once and returns `409 Conflict` on subsequent attempts.
- Deactivated users cannot log in or refresh tokens.
- Logout immediately invalidates both the refresh token and the active access token `jti`.
- `Staff` receives `403 Forbidden` on `/employees`, `/settings`, `/audit-logs`, `/purchases`, `/suppliers`, `/reports`, and `/inventory/adjustments`.
- `Manager` receives `403 Forbidden` on `/employees`, `/settings`, and `/audit-logs`.

### 2.2 Inventory & Concurrency
- Every stock mutation (sale, cancel, return, purchase receive, manual adjustment) creates an `InventoryMovement` where `quantity_before + quantity_delta == quantity_after`.
- **Overselling Prevention:** Two concurrent `POST /sales` requests each requesting 6 units when stock is 10 -> exactly one succeeds (`201`) and one fails (`409 INSUFFICIENT_STOCK`); final stock is `4`, never `-2`.
- **Idempotency:** Retrying `POST /sales` or `POST /purchases/{id}/receive` with the same `Idempotency-Key` deducts/increments stock only once.

### 2.3 Purchasing & Returns
- Partial purchase receiving updates `quantity_received` and sets status to `partially_received`; final receipt sets status to `received`.
- Attempting to receive more than `quantity_ordered - quantity_received` is rejected (`422` / `400`).
- Returning items with `restock_eligible=True` increases `current_stock`; `restock_eligible=False` (damaged/expired) records the refund without increasing `current_stock`.
- Returning more than `sold_quantity - already_returned_quantity` is rejected.

### 2.4 Financial Accuracy
- All totals, discounts, taxes, and COGS/gross profit reports match exact `Decimal` calculations with zero floating-point drift.
- Updating `product.purchase_price` after a sale does **not** alter historical gross profit for previously completed sales.
