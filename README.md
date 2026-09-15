# StockWise — Inventory & Sales Management Platform

StockWise is a full-stack inventory, purchasing, and sales management web application for small and medium-sized businesses. It centralizes product catalog management, immutable inventory tracking, supplier purchasing and payable ledgers, POS checkout and invoicing, customer returns, demand-based replenishment planning, operational low-stock alerts, and role-based access control.

## Business Problem

Small and medium retail/wholesale businesses frequently struggle with spreadsheets or disconnected tools that cause stockouts, overselling, untracked supplier balances, inconsistent pricing/cost history, and manual reporting errors. StockWise provides a single ACID-transactional system of record where every stock change, purchase receipt, sale, payment, and return is linked and auditable.

## Key Capabilities

- **Dashboard & Analytics:** Period-filtered KPIs (gross/net sales, AOV, collected payments, receivables, inventory valuation, outstanding purchases), sales trends, and payment method breakdowns.
- **Product Catalog & Categories:** SKU/barcode uniqueness within a business, configurable low-stock thresholds, opening stock initialization, and archival over hard deletion.
- **Authoritative Inventory & Ledger:** Manual stock adjustments (`INCREASE`, `DECREASE`, `SET`), immutable `InventoryMovement` history, low-stock/out-of-stock filtering, and cost valuation.
- **Purchasing & Receiving:** Full lifecycle (`DRAFT` → `ORDERED` → `PARTIALLY_RECEIVED` → `RECEIVED` / `CANCELLED`), multiple partial goods receipts (`PurchaseReceipt`), and weighted-average cost updates.
- **Supplier Finance & Statements:** Supplier payments with purchase-level allocations and reversals, supplier returns (`SUPPLIER_RETURN`) with credit confirmation workflows, and date-filtered CSV / landscape A4 PDF supplier statements.
- **Sales, POS & Returns:** Fast POS checkout, Walk-in Customer default + named customer directory, multi-payment recording (`cash`, `card`, `bank_transfer`, `mobile_wallet`, `other`), PDF invoice generation, cancellations, and customer returns with restock control and refunds.
- **Inventory Planning & Replenishment:** Historical net demand analysis (`30/60/90/180` days), explainable Reorder Point & Target Stock calculations, Pareto ABC classification, slow-moving stock detection, CSV exports, and supplier-grouped Draft PO generation.
- **Operational Notifications:** Transition-based stock alerts (`LOW_STOCK`, `OUT_OF_STOCK`, `STOCK_RECOVERED`) for Admin and Manager users, top-bar unread bell, inbox management, and durable transactional email outbox dispatch via Celery.
- **Business Administration & RBAC:** Single-business setup (`NPR` currency and `Asia/Kathmandu` timezone defaults, configurable in Settings), employee management, and three-tier RBAC (`admin`, `manager`, `staff`).

## Screenshots

| Dashboard | POS Sale & Invoice |
| :---: | :---: |
| ![StockWise Dashboard](docs/screenshots/dashboard.png) | ![Sale Invoice Detail](docs/screenshots/sale-invoice.png) |

| Supplier Financial Statement | Inventory Planning & ABC Analysis |
| :---: | :---: |
| ![Supplier Financial Statement](docs/screenshots/supplier-statement.png) | ![Inventory Planning](docs/screenshots/inventory-planning.png) |

| Operational Stock Notifications | Reports & Analytics |
| :---: | :---: |
| ![Notifications Inbox](docs/screenshots/notifications.png) | ![Reports and Exports](docs/screenshots/reports.png) |

## Technology Stack

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), PostgreSQL 16, Alembic, Argon2id, PyJWT, Redis 7, Celery, ReportLab, Pytest, HTTPX, Ruff
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui-style components, React Router, TanStack Query, Axios, React Hook Form, Zod, Recharts, Lucide Icons, Vitest, Playwright
- **Infrastructure:** Docker, Docker Compose, Mailpit (development SMTP capture)

## Architecture Overview

StockWise is built as a **layered modular monolith**:

- **Frontend (`frontend/src/`):** React SPA communicating over REST (`/api/v1`). Keeps JWT access tokens in memory only, restores sessions silently via `HttpOnly` refresh cookies, and manages server state with TanStack Query.
- **Backend (`backend/app/`):**
  - `api/v1/endpoints/` handles HTTP routing, request parsing, and RBAC dependencies.
  - `services/` owns business logic, PostgreSQL transaction boundaries, row locks, idempotency, and audit logging.
  - `repositories/` and `models/` encapsulate SQLAlchemy 2.0 async persistence.
  - `tasks/` runs Celery background tasks (password-reset emails, notification emails, outbox recovery, alert reconciliation).
- **Data & Messaging:** PostgreSQL 16 stores relational data, immutable ledgers, and the transactional email outbox; Redis 7 backs JWT access-token revocation, authentication rate limiting, and Celery queues.

See [System Architecture](docs/system-architecture.md) and [Technical Highlights](docs/technical-highlights.md) for diagrams and detailed design notes.

## Core Engineering Decisions

- **Centralized Stock Mutations (`InventoryService`):** All stock changes (sales, returns, purchase receipts, adjustments) execute through `InventoryService`, locking product rows in ascending ID order (`SELECT ... FOR UPDATE`), prohibiting negative stock, and appending immutable `InventoryMovement` rows in the same transaction.
- **Exact Monetary Math:** All prices, costs, discounts, taxes, and balances use Python `Decimal` and PostgreSQL `NUMERIC(14, 2)`—never floating-point arithmetic.
- **Idempotency Keys:** Mutating endpoints (POS checkout, payments, goods receiving, returns) support `Idempotency-Key` headers backed by `idempotency_records` to prevent duplicate effects on retries.
- **Historical Snapshots:** `SaleItem`, `PurchaseItem`, `PurchaseReceiptItem`, and return items snapshot product names, SKUs, prices, and unit costs so later catalog price edits never distort historical invoices or gross profit reports.

## Security Features

- **Password & Token Security:** Argon2id password hashing; short-lived JWT access tokens (in-memory on frontend) paired with opaque, DB-hashed `HttpOnly` refresh cookies supporting single-use rotation and reuse detection.
- **CSRF & Origin Validation:** Cookie-authenticated endpoints (`/auth/refresh`, `/auth/logout`) enforce `Origin`/`Referer` checks against `BACKEND_CORS_ORIGINS` plus a double-submit `X-CSRF-Token` header.
- **Rate Limiting & Headers:** Redis-backed throttling on `/auth/login`, `/auth/forgot-password`, and `/auth/reset-password`; `SecurityHeadersMiddleware` adds `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, and `HSTS` (in production).
- **Authoritative Backend RBAC:** Every API endpoint enforces role permissions (`admin`, `manager`, `staff`) server-side regardless of frontend UI state.

## Testing Approach

StockWise combines four verification layers (see [Testing Strategy](docs/testing-strategy.md)):

1. **Backend Unit & Integration (`pytest`):** PostgreSQL-backed integration tests covering auth rotation, CSRF/rate limiting, concurrent overselling prevention, idempotency, supplier finance constraints, inventory planning, and transactional outbox recovery.
2. **Backend Static Checks (`ruff`):** Linting and formatting checks across `app/` and `tests/`.
3. **Frontend Component & Build (`vitest`, `tsc`, `vite build`):** Component tests with Testing Library and strict TypeScript production bundling.
4. **Browser E2E & SQL Reconciliation (`Playwright`):** Real Chromium workflows against live Vite + FastAPI + PostgreSQL (`test:e2e` smoke suite and `test:e2e:acceptance` full lifecycle suite), paired with an independent raw-SQL reconciliation script (`backend/scripts/reconcile_acceptance_db.py`).

## Local Setup & Development

### Prerequisites

- Docker & Docker Compose
- Node.js 20+ and npm (for running the Vite frontend and Playwright tests locally)

### 1. Environment Configuration

Copy the root and frontend environment templates and replace placeholder secrets (`JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, `DEV_SEED_ADMIN_PASSWORD`):

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
```

> By default `.env.example` configures `BACKEND_PORT=8000` and `VITE_API_BASE_URL=http://localhost:8000/api/v1`. If you change `BACKEND_PORT` in `.env`, update `BACKEND_CORS_ORIGINS` and `frontend/.env` (`VITE_API_BASE_URL`) to match.

### 2. Start Backend Infrastructure (Docker Compose)

```bash
docker compose up -d --build
docker compose ps
```

Services started: `postgres` (PostgreSQL 16), `redis` (Redis 7), `backend` (FastAPI/Uvicorn), and `celery-worker` (Celery Worker + Beat).

To include **Mailpit** for local SMTP email inspection (`http://localhost:8025`):

```bash
docker compose --profile dev-mail up -d
```

Set `CELERY_ENABLED=true`, `SMTP_ENABLED=true`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, and `SMTP_USE_TLS=false` in `.env` when testing email delivery locally.

### 3. Run Database Migrations

```bash
docker compose exec backend alembic upgrade head
```

### 4. Seed Development Data

Minimal base seed (roles, business, settings, initial admin user, Walk-in Customer):

```bash
docker compose exec backend python -m app.db.seed
```

Full realistic demo dataset (employees, 6 categories, 5 suppliers, 20 products, customers, purchase orders & receipts, sales across 45 days, returns, refunds, and notifications):

```bash
docker compose exec backend python -m app.db.seed_demo
```

> Both seed scripts strictly refuse execution unless `APP_ENV=development` and are safe to re-run idempotently.

### 5. Start the Frontend

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

Health & API docs endpoints (replace `8000` with your `BACKEND_PORT` if customized):
- Liveness: `GET http://localhost:8000/api/v1/health`
- Readiness (PostgreSQL + Redis): `GET http://localhost:8000/api/v1/health/ready`
- OpenAPI Swagger UI (development only): `http://localhost:8000/api/v1/docs`

## Running Tests & Quality Checks

### Backend (`pytest` & `ruff`)

Create the isolated test database once if it does not already exist:

```bash
docker compose exec postgres psql -U stockwise_user -d stockwise_db -c "CREATE DATABASE stockwise_test_db;"
```

Run backend tests and lint/format checks:

```bash
docker compose exec backend pytest -v
docker compose exec backend ruff check app tests
docker compose exec backend ruff format --check app tests
```

### Frontend (`vitest`, `build`, `playwright`)

```bash
cd frontend
npm test
npm run build
npm run test:e2e              # smoke E2E against running backend + Vite (:5173)
npm run test:e2e:acceptance   # full isolated acceptance E2E (ACCEPTANCE_E2E=1)
```

## Known Limitations

- **Local Deployment Only:** StockWise has been verified in local Docker Compose and Vite development environments; it has not been deployed to or verified on an external cloud production host.
- **SMTP Relay:** Local email delivery is verified against Mailpit (`--profile dev-mail`); production SMTP provider relays have not been tested against a live external mail server.
- **Single Celery Beat Assumption:** `docker-compose.yml` runs `--beat` embedded inside a single `celery-worker` container, assuming one Beat scheduler instance.
- **Heuristic Demand Planning:** Reorder points, safety stock, ABC classification, and slow-moving detection use deterministic historical sales heuristics rather than a trained ML forecasting model.
- **Operational Supplier Ledger:** Supplier payments, allocations, credits, and statements provide operational payable tracking rather than a full double-entry general ledger or statutory tax-filing suite.

## License

No license file is currently included in this repository. All rights reserved by the repository owner unless a license is added.

## Documentation Index

- [Product Requirements](docs/product-requirements.md)
- [System Architecture](docs/system-architecture.md)
- [Technical Interview Highlights](docs/technical-highlights.md)
- [Database Schema](docs/database-schema.md)
- [Database Relationships](docs/database-relationships.md)
- [API Design](docs/api-design.md)
- [Authentication & Authorization](docs/authentication-and-authorization.md)
- [Business Rules](docs/business-rules.md)
- [Frontend Design](docs/frontend-design.md)
- [Testing Strategy](docs/testing-strategy.md)
