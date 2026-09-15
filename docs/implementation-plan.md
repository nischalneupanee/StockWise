# StockWise — Implementation Plan

This phased roadmap guides the build-out of StockWise from foundation to production readiness. Each phase ends with verifiable tests and documentation alignment.

---

## Phase 1: Foundation, Infrastructure & Database *(Completed)*
- **Backend Setup:** `backend/requirements.txt`, `backend/pyproject.toml` (Ruff + Pytest config), `app/core/config.py` (Pydantic Settings v2 with startup validation), `app/core/logging.py` (JSON logging), `app/core/exceptions.py`, `app/db/base.py`, `app/db/session.py` (async SQLAlchemy 2.0), `app/main.py` with `/api/v1/health` and `/api/v1/health/ready`.
- **Docker & Tooling:** `backend/Dockerfile` (non-root `appuser`), `docker-compose.yml` (`postgres`, `redis`, `backend` with health checks and persistent volumes).
- **Database & Migrations:** Implemented core models (`Business`, `BusinessSetting`, `Role`, `User`, `RefreshToken`, `PasswordResetToken`), configured async Alembic (`alembic/env.py`), generated and applied `fd0cd85e742c_initial_core_schema.py`, and implemented idempotent development seeding (`app/db/seed.py`).
- **Auth & Background Foundation:** Implemented Argon2id hashing, PyJWT access tokens, SHA-256 refresh token hashing (`app/core/security.py`), Redis `jti` revocation (`app/core/redis.py`), `get_current_user` / `require_roles` dependencies (`app/core/deps.py`), and minimal Celery setup (`app/tasks/`).
- **Verification:** Verified Docker build/startup, PostgreSQL & Redis connectivity, Alembic migration, idempotent seeding, health/readiness endpoints, 15/15 unit & integration tests against `stockwise_test_db`, and Ruff lint/format checks.

## Phase 2: Authentication, RBAC & Business Setup *(Completed)*
- **Auth & Security:** Implemented Argon2id password hashing, 15-minute JWT access tokens, 7-day SHA-256-hashed refresh tokens with `HttpOnly` cookie transport (`SameSite=Lax`, `path=/api/v1/auth`), PostgreSQL `FOR UPDATE` rotation & `family_id` reuse detection, Redis `jti` blacklisting on logout/password change, and single-use password reset tokens (`dev_reset_token` exposed only when `APP_ENV=development`).
- **Endpoints Implemented:** `/api/v1/auth/*` (`register-business`, `login`, `refresh`, `logout`, `me`, `change-password`, `forgot-password`, `reset-password`), `/api/v1/employees/*` (paginated list, create, detail, update, activate/deactivate), and `/api/v1/settings` (`GET`, `PATCH`).
- **Models & Migration:** Added `Customer` (with `uq_customers_one_walk_in_per_business` partial unique index), `AuditLog`, `Business.singleton_guard` / `is_active`, `User.is_initial_admin`, and `RefreshToken.business_id` / `family_id` in migration `62b48ef752ca`.
- **RBAC & Safeguards:** Centralized `RoleName` and `Permission` matrix in `app/core/rbac.py` enforced via `require_permission(...)`, plus self/initial-admin/last-admin protection.
- **Verification:** 27/27 unit & integration tests passing against `stockwise_test_db` (including concurrency tests), Ruff lint/format clean, and live HTTP API verified.

## Phase 3: Catalog, Suppliers & Inventory Core *(Completed)*
- **Modules Implemented:** Categories (`POST`, `GET`, `PATCH`, `PATCH /status`, safe `DELETE` blocked when referenced), Suppliers (`POST`, `GET`, `PATCH`, `PATCH /status`, archive `DELETE`), Products (`POST` with optional `opening_stock`, `GET` with search/filter/sort/pagination, `PATCH` forbidding direct stock edits, `PATCH /status`, archive `DELETE`).
- **Inventory Engine:** Centralized `InventoryService` with `SELECT ... FOR UPDATE` row locking, `IdempotencyRecord` (`idempotency_keys`) enforcement, append-only `InventoryMovement` ledger (`OPENING_STOCK`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`), real SQL valuation summary (`inventory_valuation_cost` and `estimated_retail_value`), low/out-of-stock queries, and `reconcile_product_stock`.
- **Migration:** Added `697028a6373a_add_categories_suppliers_products_.py` (case-insensitive category name unique index, business-scoped `SKU` unique constraint, partial unique `barcode` index, non-negative check constraints).
- **Verification:** 33/33 unit & integration tests passing against `stockwise_test_db` (including concurrent stock deductions), Ruff lint/format clean, and 30 OpenAPI paths live.

## Phase 4: Purchasing & Receiving Workflows *(Completed)*
- **Modules Implemented:** Purchase Orders (`DRAFT -> ORDERED -> PARTIALLY_RECEIVED -> RECEIVED`, or `CANCELLED`), sequential `PO-{YYYY}-{seq:06d}` and `REC-{YYYY}-{seq:06d}` numbering via locked `BusinessSetting` counters, historical product/cost snapshots on `PurchaseItem`, and immutable `PurchaseReceipt` / `PurchaseReceiptItem` history.
- **Receiving & Inventory Engine:** Extended `InventoryService.receive_purchase_items` with ascending `product.id` `FOR UPDATE` row locking, perpetual weighted-average cost updates on `Product.purchase_price`, `PURCHASE_RECEIPT` `InventoryMovement` records, and `Idempotency-Key` enforcement.
- **Cancellation Policy:** Cancelling `DRAFT`, `ORDERED`, or `PARTIALLY_RECEIVED` purchases prevents further receiving while preserving already-received stock in inventory.
- **Migration & Verification:** Applied `e8a1dd253356_add_purchase_orders_and_purchase_.py`; 36/36 unit & integration tests passing against `stockwise_test_db`, Ruff clean, and 8 purchasing OpenAPI paths live.

## Phase 5: Sales, Concurrency, Invoicing & Returns *(Completed)*
- **Sales Engine:** Implemented `Sale`, `SaleItem`, `Payment`, `SaleReturn`, `ReturnItem`, and `Refund` models (migration `b34cec13641d`) with `DRAFT -> COMPLETED -> PARTIALLY_RETURNED -> RETURNED` and `CANCELLED` lifecycle.
- **Inventory & Concurrency:** Extended `InventoryService` with `deduct_stock_for_sale` (`SALE`), `restore_stock_for_sale_reversal` (`SALE_REVERSAL`), and `restock_returned_items` (`SALE_RETURN`), locking `Product` rows in ascending `product.id` order (`FOR UPDATE`) and enforcing `Idempotency-Key` on completion, payments, cancellation, returns, and refunds.
- **Invoicing & PDF:** Sequential `{invoice_prefix}-{YYYY}-{seq:06d}` numbering via locked `BusinessSetting.next_invoice_seq` in business timezone, plus on-demand ReportLab PDF generation (`GET /sales/{id}/invoice/pdf`).
- **Verification:** 39/39 unit & integration tests passing against `stockwise_test_db` (including concurrent checkouts), Ruff lint/format clean, and 11 sales/returns OpenAPI paths live.

## Phase 6: Dashboard Analytics & Reporting *(Completed)*
- **Dashboard & Reports:** Implemented read-only SQL-aggregated `reporting_service.py` powering `GET /api/v1/dashboard/overview` (with previous-period comparison) and `/api/v1/reports/{sales,inventory,purchases,products,customers}`.
- **Date & Timezone Handling:** `date_range.py` resolves `today`, `yesterday`, `last_7_days`, `last_30_days`, `this_month`, `previous_month`, `this_year`, and `custom` (max 366 days) in `BusinessSetting.timezone`.
- **Exports:** Streaming UTF-8 CSV exports with spreadsheet formula-injection sanitization and ReportLab PDF exports (`?format=csv|pdf`) across all 5 report endpoints.
- **Verification:** 45/45 unit & integration tests passing against `stockwise_test_db`, Ruff lint/format clean, and 11 dashboard/reports OpenAPI paths live. Note: Celery/SMTP notification dispatch and audit-log query endpoint remain deferred.

## Phase 7: Frontend Application & End-to-End Integration *(Completed)*
- **Shell, Auth & Security:** Implemented React 18 + TypeScript + Vite + Tailwind CSS application in `frontend/` with `AuthProvider` (in-memory JWT access token, HttpOnly refresh cookie via `withCredentials: true`, single-flight `/auth/refresh` mutex), `ProtectedRoute` RBAC guards, and responsive `AppShell` navigation.
- **Operational Modules:** Implemented Login, Business Registration, Forgot/Reset Password, Profile, Dashboard, Products, Categories, Suppliers, Inventory (overview + ledger + two-step stock adjustments), Purchases & Goods Receiving, Sales POS & Invoice/Payments/Returns/PDF, Reports & CSV/PDF Exports, Employees, Business Settings, and Customers (analytics via `GET /api/v1/reports/customers`; dedicated `/api/v1/customers` CRUD endpoints are not yet exposed on the backend).
- **Verification:** `npm run build` (`tsc -b && vite build`) passes cleanly and 5 Vitest suites (7/7 tests) pass in `frontend/src/test/`.
