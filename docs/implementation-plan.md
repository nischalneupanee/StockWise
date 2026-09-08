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

## Phase 4: Purchasing & Receiving Workflows
- **Modules:** Purchase Orders (`draft`, `ordered`, `partially_received`, `received`, `cancelled`).
- **Receiving Engine:** Full and partial receiving with `Idempotency-Key` protection, `InventoryMovement` generation, and status transitions.
- **Verification:** Integration tests for partial receiving, over-receiving rejection, duplicate receipt idempotency, and purchase cancellation.

## Phase 5: Sales, Concurrency, Invoicing & Returns
- **Sales Engine:** Transactional sale creation with `SELECT ... FOR UPDATE` row locking ordered by `product.id`, `Idempotency-Key` enforcement, sequential invoice numbers, and `unit_cost` snapshotting.
- **Invoicing & Returns:** PDF invoice generation, sale cancellation, and return/refund workflow with per-item `restock_eligible` logic.
- **Verification:** Concurrent sale tests (verifying zero overselling), idempotency tests, return quantity bounds, and PDF generation tests.

## Phase 6: Dashboard, Reports, Notifications & Audit Logs
- **Dashboard & Reports:** Database-backed KPI queries, date-range charts, CSV/PDF report exports, and audit log viewer (`Admin`).
- **Async Notifications:** Celery tasks for low-stock, out-of-stock, and purchase receiving notifications (in-app + optional SMTP).
- **Verification:** Report calculation accuracy tests (revenue vs. COGS vs. gross profit) and notification trigger tests.

## Phase 7: Frontend Application & End-to-End Integration
- **Shell & Auth:** App layout, responsive sidebar/topbar, login, business setup wizard, token refresh interceptor, role-based route guards.
- **Feature Modules:** Build all 12 sidebar modules using React Hook Form, Zod, TanStack Query, Recharts, and shadcn/ui.
- **Polish & QA:** Loading/empty/error states, confirmation dialogs, responsive mobile views, end-to-end smoke testing, and screenshot capture.
