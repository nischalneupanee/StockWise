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

### 2.4 Dashboard (`/dashboard`)
- `GET /dashboard/overview` — Business-scoped KPIs (Sales with previous-period comparison, Inventory, Purchasing, Customers, Financial) using `preset` (`today`, `yesterday`, `last_7_days`, `last_30_days`, `this_month`, `previous_month`, `this_year`, `custom`) (*Admin, Manager, Staff*).

### 2.5 Categories (`/categories`)
- `GET /categories` — List/search/filter categories (*Admin, Manager, Staff*).
- `POST /categories` — Create category (*Admin, Manager*).
- `GET /categories/{category_id}` — Get category details (*Admin, Manager, Staff*).
- `PATCH /categories/{category_id}` — Update category (*Admin, Manager*).
- `PATCH /categories/{category_id}/status` — Archive or activate category (*Admin, Manager*).
- `DELETE /categories/{category_id}` — Hard-delete unused category; returns `409 CATEGORY_IN_USE` if referenced by products (*Admin, Manager*).

### 2.6 Products (`/products`)
- `GET /products` — List products with search (`name`, `sku`, `barcode`), `category_id`, `status`, `low_stock`, `out_of_stock`, `min_price`, `max_price`, safe sorting, and pagination (*Admin, Manager, Staff*).
- `POST /products` — Create product with unique normalized `SKU`, optional unique `barcode`, and optional `opening_stock` (*Admin, Manager*).
- `GET /products/{product_id}` — Product details (*Admin, Manager, Staff*).
- `PATCH /products/{product_id}` — Update catalog fields; forbids direct `current_stock` edits (*Admin, Manager*).
- `PATCH /products/{product_id}/status` — Archive or activate product (*Admin, Manager*).
- `DELETE /products/{product_id}` — Archive product safely (*Admin, Manager*).

### 2.7 Inventory (`/inventory`)
- `GET /inventory` — Paginated active stock overview with `stock_status` (*Admin, Manager, Staff*).
- `GET /inventory/summary` — Real database-derived stock counts, cost valuation, and estimated retail value (*Admin, Manager*).
- `GET /inventory/low-stock` — Active products with `0 < current_stock <= min_stock_threshold` (*Admin, Manager, Staff*).
- `GET /inventory/out-of-stock` — Active products with `current_stock == 0` (*Admin, Manager, Staff*).
- `GET /inventory/movements` — Append-only stock movement ledger filterable by `product_id`, `movement_type`, `actor_id`, `start_date`, `end_date` (*Admin, Manager*).
- `GET /inventory/movements/{movement_id}` — Single movement record (*Admin, Manager*).
- `POST /inventory/adjustments` — Atomic `INCREASE` / `DECREASE` / `SET` adjustment with `Idempotency-Key` support (*Admin, Manager*).

### 2.8 Suppliers (`/suppliers`) — *Admin, Manager*
- `GET /suppliers` — List/search (`name`, `contact_person`, `email`, `phone`), filter by `status`, sort, and paginate.
- `POST /suppliers` — Create supplier.
- `GET /suppliers/{supplier_id}` — Supplier details.
- `PATCH /suppliers/{supplier_id}` — Update supplier info.
- `PATCH /suppliers/{supplier_id}/status` — Archive or activate supplier.
- `DELETE /suppliers/{supplier_id}` — Archive supplier safely.

### 2.9 Purchases (`/purchases`) — *Admin, Manager*
- `GET /purchases/summary` — Operational purchase counts, ordered value, received value, and outstanding quantity.
- `GET /purchases/suppliers/{supplier_id}/history` — Paginated purchase history for a supplier.
- `POST /purchases` — Create `DRAFT` purchase order (`PO-{YYYY}-{seq:06d}`).
- `GET /purchases` — List/filter purchases by `status`, `supplier_id`, `purchase_number`, and `order_date` range.
- `GET /purchases/{purchase_id}` — Purchase order details with items and outstanding quantities.
- `PATCH /purchases/{purchase_id}` — Update `DRAFT` purchase order and recalculate totals.
- `POST /purchases/{purchase_id}/order` — Confirm `DRAFT -> ORDERED` transition (does not change stock).
- `POST /purchases/{purchase_id}/receipts` — Record full or partial stock receipt (requires `Idempotency-Key`).
- `POST /purchases/{purchase_id}/cancel` — Cancel `DRAFT`, `ORDERED`, or `PARTIALLY_RECEIVED` purchase (preserves already-received stock).
- `GET /purchases/{purchase_id}/receipts` — List immutable receipts for a purchase.
- `GET /purchases/{purchase_id}/receipts/{receipt_id}` — Retrieve single receipt details.

### 2.10 Customers (`/customers`)
- `GET /customers` — List/search customers (*All roles*).
- `POST /customers` — Create customer (*All roles*).
- `GET /customers/{id}` — Customer details + purchase history (*All roles*).
- `PATCH /customers/{id}` — Update customer (*Admin, Manager*; Walk-in Customer protected).

### 2.11 Sales, Payments, Invoices, Returns & Refunds (`/sales`, `/returns`)
- `GET /sales/summary` — Sales counts, gross/net sales, discounts, taxes, collected, receivables, refunded, and returned values (*Admin, Manager*).
- `POST /sales` — Create `DRAFT` sale (*Admin, Manager, Staff*).
- `GET /sales` — List/filter/sort/paginate sales (*Admin, Manager, Staff*).
- `GET /sales/{sale_id}` — Sale details with items (*Admin, Manager, Staff*).
- `PATCH /sales/{sale_id}` — Update `DRAFT` sale (*Admin, Manager, Staff*).
- `POST /sales/{sale_id}/complete` — Atomic checkout, stock deduction, sequential invoice number, and optional initial payment (`Idempotency-Key` required; *Admin, Manager, Staff*).
- `POST /sales/{sale_id}/cancel` — Cancel `COMPLETED` sale (with `SALE_REVERSAL` stock restoration and optional refund; `Idempotency-Key` required; *Admin, Manager*).
- `POST /sales/{sale_id}/payments` — Record payment (`Idempotency-Key` required; *Admin, Manager, Staff*).
- `GET /sales/{sale_id}/payments` — List payments for a sale (*Admin, Manager, Staff*).
- `GET /sales/{sale_id}/invoice` — Retrieve historical invoice snapshot (*Admin, Manager, Staff*).
- `GET /sales/{sale_id}/invoice/pdf` — Stream on-demand ReportLab PDF invoice (*Admin, Manager, Staff*).
- `POST /sales/{sale_id}/returns` — Process full/partial return with per-item `restock_eligible` (`Idempotency-Key` required; *Admin, Manager*).
- `GET /sales/{sale_id}/returns` — List returns for a sale (*Admin, Manager*).
- `GET /returns/{return_id}` — Retrieve single return details (*Admin, Manager*).
- `POST /sales/{sale_id}/refunds` — Record explicit refund (`Idempotency-Key` required; *Admin, Manager*).
- `GET /sales/{sale_id}/refunds` — List refunds for a sale (*Admin, Manager*).

### 2.12 Reports & Exports (`/reports`) — *Admin, Manager*
- `GET /reports/sales` — Sales analytics with `group_by=day|week|month`, payment method/status breakdowns, top products, category & customer breakdowns.
- `GET /reports/inventory` — Inventory valuation by category, period movement summary, low/out-of-stock, zero-cost stocked count, and no-movement products.
- `GET /reports/purchases` — Ordered vs. received vs. outstanding purchase values, supplier breakdown, received by product, and trends.
- `GET /reports/products` — Best-selling, slow-moving, no-sales-in-period, low-stock, and category performance.
- `GET /reports/customers` — Top customers, purchase frequency, AOV, outstanding balances, new & returning customer counts.
- `GET /reports/{sales|inventory|purchases|products|customers}/export` — Stream UTF-8 CSV (formula-injection protected) or ReportLab PDF (`format=csv|pdf`).

### 2.13 Notifications, Settings & Audit Logs
- `GET /notifications` — List user/role notifications + unread count (*All roles*).
- `PATCH /notifications/{id}/read` — Mark notification read; `POST /notifications/read-all` (*All roles*).
- `GET /settings` — View business settings (*All roles* for currency/invoice display; full config for *Admin*).
- `PATCH /settings` — Update business profile & settings (*Admin only*).
- `POST /settings/logo` — Upload business logo (*Admin only*).
- `GET /audit-logs` — Query audit trail (*Admin only*).
