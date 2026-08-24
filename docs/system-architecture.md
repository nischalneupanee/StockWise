# StockWise — System Architecture

## 1. High-Level Architecture

StockWise follows a **client-server, layered modular monolith** architecture. This provides clear separation of concerns, strong transactional consistency across inventory and sales workflows, and straightforward deployment via Docker Compose without premature microservices complexity.

```mermaid
flowchart LR
    User["Browser (Admin / Manager / Staff)"] -->|"HTTPS / JSON"| Frontend["React + TypeScript SPA (Vite)"]
    Frontend -->|"REST API (/api/v1)"| API["FastAPI Backend"]
    API -->|"SQLAlchemy 2.0 (Async/Sync)"| PG[("PostgreSQL 16")]
    API -->|"Cache / Rate Limit / JWT Blacklist"| Redis[("Redis 7")]
    API -->|"Enqueue Async Tasks"| Redis
    Celery["Celery Worker"] -->|"Consume Tasks"| Redis
    Celery -->|"Read/Write Notifications"| PG
    Celery -->|"Send Alerts (Optional)"| SMTP["SMTP Server"]
```

---

## 2. Backend Architecture (`backend/app/`)

The backend is structured into distinct layers to keep HTTP handling, business logic, and data access cleanly separated:

| Layer | Directory | Responsibility |
| :--- | :--- | :--- |
| **API / Transport** | `api/v1/endpoints/` | FastAPI routers, request parsing, dependency injection (`get_current_user`, `require_role`), HTTP status codes, and response serialization. **No business logic.** |
| **Schemas** | `schemas/` | Pydantic v2 models for strict input validation, output serialization, and pagination envelopes. |
| **Services** | `services/` | Core business logic, transaction boundaries, row-level locking, idempotency enforcement, monetary `Decimal` calculations, and audit log emission. |
| **Repositories** | `repositories/` | Encapsulated SQLAlchemy 2.0 queries, filtering, sorting, and pagination helpers. |
| **Models** | `models/` | SQLAlchemy 2.0 declarative ORM models, constraints, indexes, and relationships. |
| **Core** | `core/` | Configuration (`pydantic-settings`), Argon2id hashing, JWT creation/verification, RBAC permission dependencies, structured logging, and custom exceptions. |
| **Database** | `db/` | Engine/session lifecycle, base model metadata, and initial seed helpers. |
| **Middleware** | `middleware/` | Request ID correlation, structured access logging, and exception-to-JSON error handlers. |
| **Tasks** | `tasks/` | Celery app configuration and asynchronous tasks (low-stock alerts, email dispatch, notification fan-out). |
| **Utils** | `utils/` | PDF generation (invoices/reports), CSV streaming, file upload validation, and date/currency formatting. |

### Key Backend Design Decisions
- **Transaction Management:** Services own the database transaction (`with db.begin():` or explicit commit/rollback in unit-of-work). Multi-step operations (e.g., creating a sale, deducting stock, recording inventory movement, generating invoice number, logging audit trail) succeed or fail atomically.
- **Synchronous vs. Asynchronous Tasks:**
  - *Synchronous:* Sales, purchase receiving, returns, stock adjustments, and auth (must return immediate, consistent results).
  - *Asynchronous (Celery):* Email notifications, scheduled low-stock digest checks, and heavy report notifications.

---

## 3. Frontend Architecture (`frontend/src/`)

The frontend is a Single-Page Application (SPA) built with React 18+, TypeScript, Vite, Tailwind CSS, and shadcn/ui.

| Directory | Responsibility |
| :--- | :--- |
| `api/` | Axios client with JWT access token attachment, automatic 401 refresh-token interceptor, and typed API module functions. |
| `features/` | Domain-driven modules (`auth`, `dashboard`, `products`, `categories`, `inventory`, `suppliers`, `purchases`, `customers`, `sales`, `reports`, `notifications`, `employees`, `settings`). |
| `components/` | Reusable UI primitives (shadcn/ui), data tables, confirmation dialogs, status badges, and empty/error states. |
| `layouts/` | Authenticated application shell (responsive sidebar + top bar) and public auth layout. |
| `pages/` | Route-level page components composing feature modules. |
| `routes/` | React Router v6 configuration with `ProtectedRoute` and `RoleGuard` wrappers. |
| `hooks/` | Shared custom hooks (e.g., `useAuth`, `useDebounce`, `useCurrencyFormatter`, `usePermissions`). |
| `types/` | Shared TypeScript interfaces matching backend Pydantic schemas. |
| `utils/` | Currency/date formatters, CSV download helpers, and Zod schema helpers. |

### State Management Strategy
- **Server State:** Managed exclusively by **TanStack Query** (caching, background refetching, optimistic/invalidated mutations, pagination state).
- **Auth & UI State:** Lightweight React Context for authenticated user session/permissions and sidebar collapse state.
- **Form State:** **React Hook Form** + **Zod** resolvers for client-side validation aligned with backend schemas.

---

## 4. Infrastructure & Deployment

- **Containerization:** `docker-compose.yml` orchestrates `postgres`, `redis`, `backend` (FastAPI/Uvicorn), `celery_worker`, and `frontend` (Nginx/Vite).
- **Migrations:** Managed via **Alembic** with versioned migration scripts in `backend/alembic/`.
- **Observability:** JSON-structured application logs with request correlation IDs, `/api/v1/health` readiness endpoint checking PostgreSQL and Redis connectivity.
- **CI/CD:** GitHub Actions workflow running `ruff` / `mypy` / `pytest` for backend and `eslint` / `tsc` / `vitest` / `build` for frontend.
