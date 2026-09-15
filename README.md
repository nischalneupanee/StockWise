# StockWise — Inventory & Sales Management Platform

StockWise is a full-stack Inventory and Sales Management Web Application designed for small and medium-sized businesses to manage products, categories, inventory movements, suppliers, purchases, customers, sales, returns, reporting, and employees from a single platform.

## Technology Stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), PostgreSQL 16, Alembic, Argon2id, PyJWT, Redis, Celery, Pytest, HTTPX, Ruff
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, shadcn/ui, React Router, TanStack Query, Axios, React Hook Form, Zod, Recharts, Lucide Icons
- **Infrastructure:** Docker, Docker Compose, GitHub Actions

## Project Status

- **Phase 1 (Backend Foundation, Infrastructure & Database):** Completed.
- **Phase 2 (Authentication, RBAC, Employee Management, Business Settings, Walk-in Customer & Audit Logging):** Completed.
- **Phase 3 (Product Catalog, Categories, Suppliers & Inventory Core):** Completed.
- **Phase 4 (Purchasing & Goods Receiving Workflows):** Completed.
- **Phase 5 (Sales, Concurrency, Invoicing, Payments, Cancellation & Customer Returns):** Completed.
- **Phase 6 (Dashboard Analytics, Reporting & CSV/PDF Exports):** Completed.
- **Next Phase:** Phase 7 — Frontend Application (React + TypeScript SPA).

## Local Development Setup (Docker)

### 1. Environment Configuration
Copy the example environment file and replace all placeholder secrets/passwords:
```bash
cp .env.example .env
```
Key variables in `.env`:
- `JWT_SECRET_KEY`: Random secret key (minimum 32 characters in production).
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT`: PostgreSQL credentials and host port.
- `DATABASE_URL` / `TEST_DATABASE_URL`: Async SQLAlchemy URLs (`postgresql+asyncpg://...`).
- `REDIS_ENABLED`, `REDIS_PORT`, `REDIS_URL`: Redis connectivity for token revocation and future caching.
- `CELERY_ENABLED`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`: Optional background worker configuration.
- `DEV_SEED_*`: Development-only initial business and admin credentials (ignored/forbidden outside `APP_ENV=development`).

### 2. Build & Start Services
```bash
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```
Stop services:
```bash
docker compose down
```

### 3. Database Migrations (Alembic)
Apply migrations to a fresh database:
```bash
docker compose exec backend alembic upgrade head
```
Create a new migration after model changes:
```bash
docker compose exec backend alembic revision --autogenerate -m "describe change"
```

### 4. Development Database Seeding
Seeds default roles (`admin`, `manager`, `staff`), a development business, default settings (`NPR`, `Asia/Kathmandu`), and an initial admin user (safe to re-run, forbidden when `APP_ENV != development`):
```bash
docker compose exec backend python -m app.db.seed
```

### 5. Health & Readiness Checks
- Liveness: `GET /api/v1/health`
- Readiness (verifies PostgreSQL + Redis): `GET /api/v1/health/ready`
- Interactive OpenAPI docs: `/api/v1/docs`

### 6. Running Tests & Linting
Ensure the isolated test database exists once:
```bash
docker compose exec postgres psql -U stockwise_user -d stockwise_db -c "CREATE DATABASE stockwise_test_db;"
```
Run the test suite and Ruff checks:
```bash
docker compose exec backend pytest -v
docker compose exec backend ruff check app tests
docker compose exec backend ruff format --check app tests
```

## Customer Management

- Full business-scoped Customer CRUD (`/api/v1/customers`), search/filtering/sorting/pagination, archive/restore with `Walk-in Customer` protection, and historical purchase statistics & invoice history (`/api/v1/customers/{id}/history`).
- Integrated into POS checkout (`/sales/new`) with active customer search and Walk-in Customer default fallback.

## Development Demo Seeding

Populate a rich, idempotent development dataset (employees, 6 categories, 5 suppliers, 20 products with low/out-of-stock/archived states, 9 named customers, 6 purchase orders with receipts, 24 sales across 45 days, returns, refunds, and ledger-verified inventory movements):

```bash
docker compose exec backend python -m app.db.seed_demo
```

> Strictly blocked outside `APP_ENV=development`. Safe to run multiple times without creating duplicates.

## Frontend Setup & Development

The React + TypeScript frontend lives in `frontend/`:

```bash
cd frontend
cp .env.example .env   # set VITE_API_BASE_URL if backend is not on :8000
npm install
npm run dev            # http://localhost:5173
```

Run production type-check/build and Vitest component tests:
```bash
cd frontend
npm run build
npm test
```

## Security & Production Configuration

- **CSRF Protection:** Cookie-authenticated endpoints (`POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`) enforce `Origin`/`Referer` checks against `BACKEND_CORS_ORIGINS` plus a double-submit `stockwise_csrf_token` cookie / `X-CSRF-Token` header.
- **Rate Limiting:** Redis-backed throttling protects `/auth/login`, `/auth/forgot-password`, and `/auth/reset-password` (configurable via `LOGIN_RATE_LIMIT_*` and `PASSWORD_RESET_RATE_LIMIT_*` in `.env`).
- **SMTP Email Delivery & Celery Worker:**
  - `docker compose up -d` starts `postgres`, `redis`, `backend`, and `celery-worker`.
  - For local email testing with Mailpit, run `docker compose --profile dev-mail up -d` and set `CELERY_ENABLED=true`, `SMTP_ENABLED=true`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_USE_TLS=false` in `.env`. Inspect captured emails at `http://localhost:8025`.
  - Diagnose worker task failures with `docker compose logs -f celery-worker` and `docker compose exec backend celery -A app.tasks.celery_app:celery_app inspect ping`.
  - In production, omit `--profile dev-mail` and set real SMTP credentials in `.env` (never commit real credentials).
- **Production Guards:** `APP_ENV=production` requires `APP_DEBUG=false`, a 32+ character non-placeholder `JWT_SECRET_KEY`, and non-wildcard `BACKEND_CORS_ORIGINS`; OpenAPI docs are disabled in production and `SecurityHeadersMiddleware` adds `HSTS`, `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, and `Referrer-Policy`.

## Documentation

All architecture, database, API, security, and implementation planning documents are located in `docs/`:

- [Product Requirements](docs/product-requirements.md)
- [System Architecture](docs/system-architecture.md)
- [Database Schema](docs/database-schema.md)
- [Database Relationships](docs/database-relationships.md)
- [API Design](docs/api-design.md)
- [Authentication & Authorization](docs/authentication-and-authorization.md)
- [Business Rules](docs/business-rules.md)
- [Frontend Design](docs/frontend-design.md)
- [Implementation Plan](docs/implementation-plan.md)
- [Testing Strategy](docs/testing-strategy.md)
