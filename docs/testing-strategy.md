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

- **Implemented & Verified (Phase 2 — 27 tests passing):**
  - Unit (`test_config.py`, `test_rbac.py`, `test_security.py`): Settings validation, RBAC matrix, Argon2id hashing, JWT creation/expiry, refresh token hashing.
  - Integration (`test_health_and_db.py`, `test_models_and_auth_deps.py`, `test_auth_flows.py`, `test_employees_settings_audit.py`): Health/readiness, Alembic migrations, DB constraints, business registration & concurrency lock, walk-in customer uniqueness, login/logout/refresh rotation & reuse detection, concurrent refresh, password change/reset, employee CRUD & safeguards, settings RBAC/validation, and audit logging.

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
