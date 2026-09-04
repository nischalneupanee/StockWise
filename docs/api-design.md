# StockWise — API Design

## 1. API Conventions

- **Base URL:** `/api/v1`
- **Content Type:** `application/json` (except `multipart/form-data` for image/logo uploads and `text/csv` / `application/pdf` for exports).
- **Pagination:** Standard query params `page` (default `1`) and `page_size` (default `20`, max `100`).
  ```json
  {
    "items": [],
    "total": 125,
    "page": 1,
    "page_size": 20,
    "total_pages": 7
  }
  ```
- **Error Envelope:** Consistent structured error response across all endpoints:
  ```json
  {
    "error": {
      "code": "INSUFFICIENT_STOCK",
      "message": "Insufficient stock for SKU 'SKU-101'. Available: 3, Requested: 5.",
      "details": { "product_id": "...", "available": 3, "requested": 5 }
    }
  }
  ```
- **Idempotency:** Mutating financial/inventory endpoints (`POST /sales`, `POST /purchases/{id}/receive`, `POST /returns`) accept/require an `Idempotency-Key` header (UUIDv4).

---

## 2. Endpoint Modules

### 2.1 Health (`/health`)
- `GET /health` — Public readiness check (verifies PostgreSQL and Redis connectivity).

### 2.2 Authentication (`/auth`)
- `POST /auth/register-business` — One-time initial business, settings, roles, initial Admin, and Walk-in Customer registration (locked once business exists).
- `POST /auth/login` — Authenticate with email/password; returns access token and sets `HttpOnly` refresh cookie.
- `POST /auth/refresh` — Rotate refresh token atomically and issue new access token.
- `POST /auth/logout` — Idempotently revoke refresh token and blacklist current access token `jti` in Redis.
- `GET /auth/me` — Get current authenticated user profile.
- `PATCH /auth/me` — Update permitted profile fields (`full_name`, `phone`).
- `POST /auth/change-password` — Change current user's password (revokes active sessions).
- `POST /auth/forgot-password` — Request single-use password reset token (returns `dev_reset_token` only in `development`).
- `POST /auth/reset-password` — Complete password reset with token and revoke active sessions.

### 2.3 Employees (`/employees`) — *Admin only*
- `GET /employees` — List employees (paginated, filter by role/status).
- `POST /employees` — Create employee with assigned role (`admin`, `manager`, `staff`).
- `GET /employees/{id}` — Get employee details.
- `PATCH /employees/{id}` — Update employee profile or role.
- `PATCH /employees/{id}/status` — Activate or deactivate employee account.

### 2.4 Dashboard (`/dashboard`) — *Authenticated (financial profit hidden for Staff)*
- `GET /dashboard/summary` — KPIs (sales count, revenue, gross profit, stock value, low/out-of-stock counts, pending purchases, total customers).
- `GET /dashboard/charts/sales-performance` — Time-series revenue & profit by `range` (`7d`, `30d`, `90d`, `custom`).
- `GET /dashboard/top-products` — Top-selling products by quantity and revenue.
- `GET /dashboard/recent-activity` — Recent sales, low-stock alerts, and recent stock movements.

### 2.5 Categories (`/categories`)
- `GET /categories` — List/search categories (*All roles*).
- `POST /categories` — Create category (*Admin, Manager*).
- `PATCH /categories/{id}` — Update category (*Admin, Manager*).
- `DELETE /categories/{id}` — Delete category if no products are assigned (*Admin, Manager*).

### 2.6 Products (`/products`)
- `GET /products` — List products with search (`q`), `category_id`, `status`, `stock_status` (`low`, `out`), sorting, and pagination (*All roles*).
- `POST /products` — Create product with unique SKU (*Admin, Manager*).
- `GET /products/{id}` — Product details (*All roles*).
- `PATCH /products/{id}` — Update product details/prices/threshold (*Admin, Manager*).
- `POST /products/{id}/image` — Upload/replace product image (*Admin, Manager*).
- `PATCH /products/{id}/archive` — Archive/restore product (*Admin, Manager*).

### 2.7 Inventory (`/inventory`)
- `GET /inventory/overview` — Stock levels, valuation, low-stock & out-of-stock lists (*All roles*; valuation restricted to *Admin, Manager*).
- `GET /inventory/movements` — Paginated stock movement ledger filterable by `product_id`, `movement_type`, and date range (*Admin, Manager*).
- `POST /inventory/adjustments` — Perform manual stock-in, stock-out, or correction with reason (*Admin, Manager*).

### 2.8 Suppliers (`/suppliers`) — *Admin, Manager*
- `GET /suppliers` — List/search suppliers.
- `POST /suppliers` — Create supplier.
- `GET /suppliers/{id}` — Supplier details + purchase history summary.
- `PATCH /suppliers/{id}` — Update supplier info/status.

### 2.9 Purchases (`/purchases`) — *Admin, Manager*
- `GET /purchases` — List/filter purchases by status, supplier, and date range.
- `POST /purchases` — Create purchase order (`draft` or `ordered`).
- `GET /purchases/{id}` — Purchase order details with items and receipt history.
- `PATCH /purchases/{id}` — Update `draft` purchase order or transition `draft -> ordered`.
- `POST /purchases/{id}/receive` — Record full or partial stock receipt (requires `Idempotency-Key`).
- `POST /purchases/{id}/cancel` — Cancel `draft` or `ordered` purchase.

### 2.10 Customers (`/customers`)
- `GET /customers` — List/search customers (*All roles*).
- `POST /customers` — Create customer (*All roles*).
- `GET /customers/{id}` — Customer details + purchase history (*All roles*).
- `PATCH /customers/{id}` — Update customer (*Admin, Manager*; Walk-in Customer protected).

### 2.11 Sales & Returns (`/sales`, `/returns`)
- `GET /sales` — List/filter sales by invoice number, customer, payment status, date range (*All roles*).
- `POST /sales` — Create sale atomically with `Idempotency-Key` (*All roles*).
- `GET /sales/{id}` — Full invoice details (*All roles*).
- `GET /sales/{id}/invoice.pdf` — Download/stream printable PDF invoice (*All roles*).
- `POST /sales/{id}/payments` — Record additional payment on `partial`/`unpaid` sale (*All roles*).
- `POST /sales/{id}/cancel` — Cancel sale and reverse inventory (*Admin, Manager*).
- `POST /returns` — Process full or partial return with `restock_eligible` per item (*Admin, Manager*).
- `GET /returns` — List return records (*Admin, Manager*).

### 2.12 Reports (`/reports`) — *Admin, Manager*
- `GET /reports/sales` — Daily, weekly, monthly, or custom range sales report.
- `GET /reports/gross-profit` — Revenue, COGS, and estimated gross profit breakdown.
- `GET /reports/products` — Product-level sales performance.
- `GET /reports/inventory` — Stock valuation & low-stock report.
- `GET /reports/purchases` — Purchase & supplier spend report.
- `GET /reports/customers` — Customer purchase summary report.
- `GET /reports/{report_type}/export` — Export as `format=csv` or `format=pdf`.

### 2.13 Notifications, Settings & Audit Logs
- `GET /notifications` — List user/role notifications + unread count (*All roles*).
- `PATCH /notifications/{id}/read` — Mark notification read; `POST /notifications/read-all` (*All roles*).
- `GET /settings` — View business settings (*All roles* for currency/invoice display; full config for *Admin*).
- `PATCH /settings` — Update business profile & settings (*Admin only*).
- `POST /settings/logo` — Upload business logo (*Admin only*).
- `GET /audit-logs` — Query audit trail (*Admin only*).
