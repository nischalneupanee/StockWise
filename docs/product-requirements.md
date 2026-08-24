# StockWise — Product Requirements Document (PRD)

## 1. Product Vision & Scope

**StockWise** is a full-stack Inventory and Sales Management Web Application built for small and medium-sized businesses (SMBs). It provides a centralized, reliable, and auditable platform for business owners and authorized staff to manage products, categories, inventory movements, suppliers, purchasing, customers, sales, returns, reporting, and employee access.

### Scope Boundaries
- **Single-Business Deployment:** StockWise is designed for a single business entity per deployment (not a multi-tenant SaaS).
- **Initial Locale & Currency:** Defaults to Nepalese Rupee (`NPR`) and `Asia/Kathmandu` timezone, with configurable currency, tax, and invoice settings.
- **No Fabricated Metrics:** All dashboard KPIs, charts, and reports must be computed from persisted PostgreSQL records.

---

## 2. User Roles & Personas

| Role | Description | Key Responsibilities |
| :--- | :--- | :--- |
| **Admin** | Business owner or system administrator | Full system access: business registration/settings, employee & role management, audit logs, all inventory/purchase/sales/report operations. |
| **Manager** | Store or operations manager | Day-to-day operations: products, categories, inventory adjustments, suppliers, purchases & receiving, customers, sales & returns, operational/business reports. Cannot modify business security settings or manage Admin accounts. |
| **Staff** | Cashier / sales associate | Frontline operations: view products & stock, process sales & view invoices, view/create basic customer records. Cannot access financial profit reports, employee management, audit logs, or business settings. |

---

## 3. Functional Requirements by Module

### 3.1 Authentication & User Management
- **FR-AUTH-01:** Initial business registration creates the `Business`, default `BusinessSetting`, default Walk-in Customer, and the first `Admin` account. Once a business exists, public business registration is disabled.
- **FR-AUTH-02:** Users log in with email and password; passwords are verified against Argon2id hashes.
- **FR-AUTH-03:** Issue short-lived JWT access tokens (15 minutes) and rotatable refresh tokens (7 days) tracked in the database.
- **FR-AUTH-04:** Logout revokes the active refresh token and blacklists the current access token `jti` in Redis until expiry.
- **FR-AUTH-05:** Authenticated users can view their profile and change their password (which revokes existing sessions).
- **FR-AUTH-06:** Password reset workflow via time-limited, single-use reset tokens (delivered via configurable SMTP in production or logged in development).
- **FR-AUTH-07:** Admins can create employees, assign roles (`Manager`, `Staff`, or `Admin`), and activate/deactivate accounts. Deactivated users cannot log in or refresh tokens.

### 3.2 Dashboard
- **FR-DASH-01:** Display real-time KPIs computed from database records: Total Sales Count, Total Revenue, Estimated Gross Profit, Total Products, Total Stock Value (cost basis), Low-Stock Products Count, Out-of-Stock Products Count, Total Customers, and Pending Purchases Count.
- **FR-DASH-02:** Display interactive sales performance charts (revenue & profit over selectable date ranges).
- **FR-DASH-03:** Display Top-Selling Products, Recent Sales, Low-Stock Alerts table, and Recent Stock Movements.
- **FR-DASH-04:** Restrict financial profit metrics on the dashboard for `Staff` users.

### 3.3 Product & Category Management
- **FR-PROD-01:** Create, edit, search, filter, sort, paginate, and archive (soft-delete) products.
- **FR-PROD-02:** Product attributes: name, description, unique `SKU`, optional `barcode`, `category_id`, `purchase_price`, `selling_price`, `current_stock`, `min_stock_threshold`, `image_url`, and `status` (`active`, `archived`).
- **FR-PROD-03:** `SKU` must be unique within the business (case-insensitive or normalized uppercase).
- **FR-PROD-04:** Create, edit, and safely delete categories (prevent deletion if active products are assigned, or require reassignment).

### 3.4 Inventory Management
- **FR-INV-01:** View current stock levels, inventory valuation (`SUM(current_stock * purchase_price)`), low-stock items (`0 < current_stock <= min_stock_threshold`), and out-of-stock items (`current_stock == 0`).
- **FR-INV-02:** Perform manual stock-in, stock-out, and stock adjustment operations with mandatory reason codes and notes.
- **FR-INV-03:** Every stock quantity change (via sale, purchase receipt, return, cancellation, or manual adjustment) must atomically create an immutable `InventoryMovement` record capturing `quantity_before`, `quantity_delta`, and `quantity_after`.

### 3.5 Supplier & Purchase Management
- **FR-SUP-01:** Manage suppliers (name, contact person, phone, email, address, notes, status) and view supplier purchase history.
- **FR-PUR-01:** Create purchase orders with multiple line items (`product_id`, `quantity_ordered`, `unit_cost`), calculating subtotals and totals.
- **FR-PUR-02:** Track purchase status: `draft`, `ordered`, `partially_received`, `received`, `cancelled`.
- **FR-PUR-03:** Support full and partial stock receiving. Receiving stock must use an idempotency key so repeated requests never double-count inventory.
- **FR-PUR-04:** Cancel `draft` or `ordered` purchases safely.

### 3.6 Customer Management
- **FR-CUST-01:** Manage customers (name, phone, email, address, notes, status) and view customer purchase history.
- **FR-CUST-02:** Provide a system-managed `Walk-in Customer` for quick/anonymous retail sales that cannot be deleted.

### 3.7 Sales, Invoicing & Returns
- **FR-SALE-01:** Create sales with multiple line items, optional line/order discounts, tax calculation, customer selection (defaulting to Walk-in Customer), payment method (`cash`, `card`, `bank_transfer`, `mobile_wallet`, `credit`), and payment status (`paid`, `partial`, `unpaid`).
- **FR-SALE-02:** Generate unique sequential invoice numbers (e.g., `INV-2026-000001`).
- **FR-SALE-03:** Deduct stock atomically inside a database transaction using row-level locking (`SELECT ... FOR UPDATE`) to prevent negative inventory and concurrent overselling.
- **FR-SALE-04:** Enforce idempotency on sale creation to prevent duplicate charges/deductions on retries.
- **FR-SALE-05:** View, print, and export invoices as PDF.
- **FR-SALE-06:** Cancel eligible sales (reversing inventory) and process full/partial returns with `restock_eligible` per item.

### 3.8 Reports & Analytics
- **FR-REP-01:** Generate Daily, Weekly, Monthly, and Custom Date Range sales reports.
- **FR-REP-02:** Generate Product Sales, Inventory Valuation, Low-Stock, Purchase, Supplier, Customer, and Estimated Gross Profit reports.
- **FR-REP-03:** Clearly separate Revenue, Cost of Goods Sold (COGS), and Estimated Gross Profit.
- **FR-REP-04:** Export reports as CSV and PDF.

### 3.9 Notifications & Business Settings
- **FR-NOTIF-01:** Generate in-app notifications (and optional background email alerts via Celery) for low-stock, out-of-stock, and purchase receiving events.
- **FR-SET-01:** Configure business name, logo, contact info, address, currency code, default tax rate, invoice prefix, and default low-stock threshold.

---

## 4. Non-Functional Requirements

- **Security:** Argon2id password hashing, RBAC enforced on every backend endpoint, parameterized SQLAlchemy queries, CORS allowlisting, rate limiting on auth endpoints, and audit logging of sensitive actions.
- **Reliability:** ACID transactions for all financial/inventory mutations; idempotency keys on mutating workflows.
- **Precision:** Fixed-precision `NUMERIC(14, 2)` / `Decimal` for all monetary calculations; timezone-aware `TIMESTAMPTZ` timestamps.
- **Maintainability:** Layered backend architecture (Endpoints -> Services -> Repositories -> Models) and feature-based frontend architecture.

---

## 5. Resolved Product & Architectural Decisions

1. **Single-Business Mode:** Public registration is a one-time setup endpoint (`/auth/register-business`). A `business_id` foreign key is still maintained on core entities for clean relational structure and future-proofing, while all queries scope to the single configured business.
2. **Discrete Inventory Units:** Stock quantities are modeled as `INTEGER` (`>= 0`) for SKU-based retail/wholesale accuracy.
3. **Historical Cost Snapshotting:** `SaleItem` snapshots `unit_cost` from `Product.purchase_price` at the moment of sale so historical gross profit reports remain accurate if supplier prices change later.
4. **In-App + Optional Email Notifications:** Notifications are always persisted in PostgreSQL (`notifications` table) for the UI bell/inbox; Celery dispatches emails only when `SMTP_ENABLED=true`.
