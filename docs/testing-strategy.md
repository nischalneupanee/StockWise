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
