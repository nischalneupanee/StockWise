# StockWise — Implementation Plan

This phased roadmap guides the build-out of StockWise from foundation to production readiness. Each phase ends with verifiable tests and documentation alignment.

---

## Phase 1: Foundation, Infrastructure & Database *(Completed)*
- **Backend Setup:** `backend/requirements.txt`, `backend/pyproject.toml` (Ruff + Pytest config), `app/core/config.py` (Pydantic Settings v2 with startup validation), `app/core/logging.py` (JSON logging), `app/core/exceptions.py`, `app/db/base.py`, `app/db/session.py` (async SQLAlchemy 2.0), `app/main.py` with `/api/v1/health` and `/api/v1/health/ready`.
- **Docker & Tooling:** `backend/Dockerfile` (non-root `appuser`), `docker-compose.yml` (`postgres`, `redis`, `backend` with health checks and persistent volumes).
- **Database & Migrations:** Implemented core models (`Business`, `BusinessSetting`, `Role`, `User`, `RefreshToken`, `PasswordResetToken`), configured async Alembic (`alembic/env.py`), generated and applied `fd0cd85e742c_initial_core_schema.py`, and implemented idempotent development seeding (`app/db/seed.py`).
- **Auth & Background Foundation:** Implemented Argon2id hashing, PyJWT access tokens, SHA-256 refresh token hashing (`app/core/security.py`), Redis `jti` revocation (`app/core/redis.py`), `get_current_user` / `require_roles` dependencies (`app/core/deps.py`), and minimal Celery setup (`app/tasks/`).
- **Verification:** Verified Docker build/startup, PostgreSQL & Redis connectivity, Alembic migration, idempotent seeding, health/readiness endpoints, 15/15 unit & integration tests against `stockwise_test_db`, and Ruff lint/format checks.

## Phase 2: Authentication, RBAC & Business Setup
- **Auth & Security:** Argon2id password hashing, JWT access tokens, `refresh_tokens` persistence & rotation, Redis `jti` revocation blacklist, rate limiting on auth routes.
- **Endpoints:** `/auth/register-business`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/me`, `/auth/change-password`, `/auth/forgot-password`, `/auth/reset-password`.
- **Employee & Settings:** `/employees` CRUD + activation/deactivation, `/settings` read/update, automatic Walk-in Customer creation on business setup.
- **Verification:** Pytest integration tests for registration lock, login, token rotation, logout revocation, and RBAC permission boundaries (`Admin`, `Manager`, `Staff`).

## Phase 3: Catalog, Suppliers & Inventory Core
- **Modules:** Categories, Products (with unique SKU enforcement & image upload), Suppliers, Customers.
- **Inventory Engine:** `InventoryService` handling manual stock-in, stock-out, and stock adjustments with mandatory `InventoryMovement` creation.
- **Verification:** Unit & integration tests verifying SKU uniqueness, category deletion safety, inventory valuation, and movement audit trail accuracy.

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
