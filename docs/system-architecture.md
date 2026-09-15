# StockWise — System Architecture

## 1. High-Level Architecture

StockWise follows a **client-server, layered modular monolith** architecture. This provides clear separation of concerns, strong ACID transactional consistency across inventory, purchasing, and sales workflows, and straightforward local orchestration via Docker Compose without premature microservices complexity.

```mermaid
flowchart LR
    User["Browser (Admin / Manager / Staff)"] -->|"HTTP / JSON + HttpOnly Cookie"| Frontend["React + TypeScript SPA (Vite)"]
    Frontend -->|"REST API (/api/v1)"| API["FastAPI Backend"]
    API -->|"SQLAlchemy 2.0 Async"| PG[("PostgreSQL 16")]
    API -->|"JWT Revocation / Rate Limiting"| Redis[("Redis 7")]
    API -->|"Enqueue Async Tasks"| Redis
    Celery["Celery Worker + Beat"] -->|"Consume Tasks & Schedules"| Redis
    Celery -->|"Poll Outbox / Update Delivery State"| PG
    Celery -->|"Send Emails (Dev: Mailpit)"| SMTP["SMTP Server"]
```

---

## 2. Backend Architecture (`backend/app/`)

The backend is structured into distinct layers to keep HTTP handling, business logic, and data access cleanly separated:

| Layer | Directory | Responsibility |
| :--- | :--- | :--- |
| **API / Transport** | `api/v1/endpoints/` | FastAPI routers, request parsing, dependency injection (`get_current_user`, `require_permission`), HTTP status codes, and response serialization. **No business logic.** |
| **Schemas** | `schemas/` | Pydantic v2 models for strict input validation, output serialization, and pagination envelopes. |
| **Services** | `services/` | Core business logic, transaction boundaries, PostgreSQL row-level locking, idempotency enforcement, monetary `Decimal` calculations, and audit log emission. |
| **Repositories** | `repositories/` | Encapsulated SQLAlchemy 2.0 queries, filtering, sorting, and pagination helpers. |
| **Models** | `models/` | SQLAlchemy 2.0 declarative ORM models, check constraints, unique indexes, and relationships. |
| **Core** | `core/` | Configuration (`pydantic-settings`), Argon2id hashing, JWT creation/verification, RBAC permission mappings, structured logging, and custom exceptions. |
| **Database** | `db/` | Async engine/session lifecycle, declarative base metadata, and development seeders (`seed.py`, `seed_demo.py`). |
| **Middleware** | `middleware/` | Request ID correlation, security headers (`SecurityHeadersMiddleware`), and exception-to-JSON error handlers. |
| **Tasks** | `tasks/` | Celery app configuration and asynchronous tasks (password-reset emails, notification emails, outbox recovery, alert reconciliation). |
| **Utils** | `utils/` | PDF generation (invoices, supplier statements, reports), formula-safe CSV streaming, and date/currency formatting. |

### Key Backend Design Decisions

- **Centralized `InventoryService` & Immutable Ledger:** Every stock mutation (opening stock, manual adjustment, purchase receipt, supplier return, POS sale, sale cancellation, customer return) must pass through `InventoryService`. It locks target `Product` rows in ascending `product_id` order (`SELECT ... FOR UPDATE`) to prevent deadlocks and overselling, validates non-negative stock, updates `Product.current_stock`, and appends an immutable `InventoryMovement` row (`previous_quantity + quantity_change == new_quantity`) within the same transaction.
- **Exact Financial Arithmetic:** All monetary amounts, prices, costs, taxes, discounts, and supplier/customer balances use Python `Decimal` and PostgreSQL `NUMERIC(14, 2)`, avoiding IEEE-754 floating-point rounding drift.
- **Idempotency Enforcement:** Mutating endpoints such as POS checkout, payment recording, purchase receiving, and supplier returns accept an `Idempotency-Key` header backed by `idempotency_records` (scoped by business, endpoint, and request hash) so retries never duplicate stock or financial effects.
- **Transactional Notification Outbox:** Stock threshold transitions (`LOW_STOCK`, `OUT_OF_STOCK`, `STOCK_RECOVERED`) persist in-app `Notification` records alongside `NotificationEmailOutbox` rows in the same PostgreSQL transaction. Post-commit hooks dispatch Celery tasks, while a `worker_ready` startup sweep and a 30-second Celery Beat task (`stockwise.recover_email_outbox`) claim pending/retryable rows with `FOR UPDATE SKIP LOCKED` (bounded to `max_attempts=5`). In-app notifications remain visible even if SMTP is disabled or fails.
- **Authentication & RBAC:** Passwords use Argon2id. Access tokens are short-lived JWTs (stored in memory on the frontend) while refresh tokens are opaque random secrets stored hashed in PostgreSQL and delivered via `HttpOnly` cookies with single-use rotation and reuse detection. Cookie endpoints (`/auth/refresh`, `/auth/logout`) enforce `Origin`/`Referer` checks plus a double-submit `X-CSRF-Token` header. Backend RBAC (`admin`, `manager`, `staff`) is authoritative on every endpoint.

---

## 3. Frontend Architecture (`frontend/src/`)

The frontend is a Single-Page Application (SPA) built with React 18, TypeScript, Vite, Tailwind CSS, and shadcn/ui-style components.

| Directory | Responsibility |
| :--- | :--- |
| `api/` | Axios client with in-memory access token attachment, single-flight 401 refresh interceptor, CSRF header forwarding, and typed API modules. |
| `components/` | Reusable UI primitives (`ui/`), `DataTable`, `ConfirmDialog`, `StatusBadge`, `CurrencyDisplay`, `DateDisplay`, and loading/empty/error states. |
| `features/` | Feature-scoped components such as `NotificationBell`. |
| `hooks/` | Shared custom hooks (`useAuth`, `useDebounce`, `useCurrencyFormatter`, `usePermissions`). |
| `layouts/` | Authenticated application shell (collapsible sidebar + top bar). |
| `pages/` | Route-level page components covering Dashboard, Products, Categories, Inventory, Planning, Suppliers, Purchases, Sales/POS, Customers, Reports, Notifications, Employees, Settings, and Auth. |
| `routes/` | React Router v6 route guards (`ProtectedRoute`, `RoleGuard`). |
| `types/` | TypeScript interfaces aligned with backend Pydantic schemas. |
| `utils/` | Currency/date formatters, idempotency key helpers, and CSV download helpers. |

### State Management Strategy
- **Server State:** Managed by **TanStack Query** (caching, background refetching, mutation invalidation, pagination/filter state).
- **Auth & UI State:** React Context (`AuthContext`) keeping the JWT access token strictly in memory (never `localStorage` or `sessionStorage`), restoring sessions silently via the `HttpOnly` refresh cookie.
- **Form State:** **React Hook Form** + **Zod** resolvers for client-side validation aligned with backend rules.

---

## 4. Infrastructure & Local Orchestration

- **Docker Compose (`docker-compose.yml`):** Orchestrates `postgres` (PostgreSQL 16), `redis` (Redis 7), `backend` (FastAPI + Uvicorn), `celery-worker` (Celery Worker + Beat), and optional `mailpit` (via `--profile dev-mail` for local SMTP inspection on `:8025`). The Vite frontend dev server runs locally on `:5173`.
- **Migrations:** Managed exclusively via **Alembic** with versioned migrations in `backend/alembic/versions/`.
- **Observability:** JSON-structured application logs with request correlation IDs, `/api/v1/health` liveness probe, and `/api/v1/health/ready` readiness probe verifying PostgreSQL and Redis connectivity.
