# StockWise — Frontend Design System & UX Architecture

## 1. Visual & Aesthetic Direction

StockWise is designed as a clean, modern, commercial-grade B2B SaaS interface prioritizing scannability, data density without clutter, and fast keyboard/mouse workflows.

- **Typography:** `Inter` (UI & body) + `JetBrains Mono` / tabular numerals (`tabular-nums`) for SKUs, invoice numbers, quantities, and currency amounts so columns align cleanly.
- **Color Palette (Restrained SaaS Neutral + Semantic Accents):**
  - **Background / Canvas:** `#F8FAFC` (Slate 50)
  - **Surface / Cards:** `#FFFFFF` with subtle `#E2E8F0` (Slate 200) 1px borders
  - **Primary Accent:** `#0F172A` (Slate 900) / `#2563EB` (Blue 600) for primary CTAs and active nav indicators
  - **Semantic Status:** Emerald (`#059669`) for Paid/In-Stock/Received, Amber (`#D97706`) for Low-Stock/Partial, Rose (`#E11D48`) for Out-of-Stock/Cancelled/Overdue.
- **Layout:**
  - Fixed collapsible **Sidebar** (240px expanded, 64px collapsed, drawer on mobile).
  - Sticky **Top Bar** (64px) with page title/breadcrumbs, global quick search trigger, notification bell (with unread badge), and user profile dropdown.

---

## 2. Role-Aware Navigation Structure

| Sidebar Item | Route | Visible To |
| :--- | :--- | :--- |
| **Dashboard** | `/dashboard` | Admin, Manager, Staff |
| **Products** | `/products` | Admin, Manager, Staff |
| **Categories** | `/categories` | Admin, Manager, Staff |
| **Inventory** | `/inventory` | Admin, Manager, Staff |
| **Planning** | `/inventory-planning` | Admin, Manager |
| **Purchases** | `/purchases` | Admin, Manager |
| **Sales** | `/sales` | Admin, Manager, Staff |
| **Customers** | `/customers` | Admin, Manager, Staff |
| **Suppliers** | `/suppliers` | Admin, Manager |
| **Reports** | `/reports` | Admin, Manager |
| **Notifications** | `/notifications` | Admin, Manager |
| **Employees** | `/employees` | Admin |
| **Settings** | `/settings` | Admin |

---

## 3. Core Screen Patterns

### 3.1 Dashboard (`/dashboard`)
- **Top Filter Bar:** Date range selector (`Today`, `7D`, `30D`, `This Month`, `Custom`).
- **KPI Row:** 4–6 concise metric cards (Revenue, Total Sales, Estimated Gross Profit *(Admin/Manager)*, Stock Value *(Admin/Manager)*, Low/Out-of-Stock Alerts, Pending Purchases).
- **Charts & Tables Grid:**
  - Recharts Area/Bar chart for Sales & Profit performance.
  - Top-Selling Products card.
  - Low-Stock Alerts table with quick "Restock / Create Purchase" action.
  - Recent Sales & Recent Stock Movements tabs.

### 3.2 Data Tables (Products, Sales, Purchases, Inventory, Customers, Suppliers)
- Unified `DataTable` component built on shadcn/ui Table:
  - Debounced search input + status/category/date filter chips.
  - Server-side sorting & pagination controls (`page`, `page_size`).
  - Skeleton loading rows, contextual empty states with primary CTA, and inline error retry banners.

### 3.3 Sales & POS Checkout (`/sales/new`)
- Split-pane or clean two-column layout:
  - **Left:** Product search (by name, SKU, or barcode) + quick-add cart table with quantity steppers, unit price, and permitted line discount.
  - **Right:** Customer selector (defaults to `Walk-in Customer`), order discount, tax summary, payment method, paid amount, and **Complete Sale** button (generates `Idempotency-Key` per submission attempt to prevent double-clicks).
- Post-sale modal/drawer with **Print Invoice** and **Download PDF** actions.

### 3.4 Interaction & Accessibility Standards
- **Forms:** React Hook Form + Zod validation with inline field errors.
- **Destructive Actions:** Always gated by `ConfirmDialog` (e.g., cancelling a sale/purchase, archiving a product, deactivating an employee).
- **Feedback:** Toast notifications (`sonner` / shadcn toast) for every mutation success/failure.
- **Responsiveness:** Mobile-first breakpoints (`sm`, `md`, `lg`, `xl`); tables scroll horizontally cleanly on small screens; sidebar collapses into a slide-over drawer.

### 3.5 Backend Integration Notes
- **Idempotency:** Checkout, payment recording, sale cancellation, returns, refunds, stock adjustments, and goods receiving send `Idempotency-Key` headers generated via `newIdempotencyKey()`.
- **Customers & POS Selection:** `CustomersPage` (`/customers`) and `CustomerDetailPage` (`/customers/:customerId`) connect to `/api/v1/customers` CRUD, archival, and `/history` endpoints; `NewSalePage` (`/sales/new`) supports searching active customers with `Walk-in Customer` (`customer_id: null`) as the default.
- **Supplier Finance & Returns:** `SuppliersPage` (`/suppliers`) displays `Outstanding Payable` and `Last Purchase`; `SupplierDetailPage` (`/suppliers/:supplierId`) provides Overview KPIs, Purchase History, Payments (record + reverse), Supplier Returns (complete + credit decision), and Financial Statement with date-filtered CSV & PDF exports; `PurchaseDetailPage` (`/purchases/:purchaseId`) displays `Purchase Financial Summary` and `Return to Supplier` workflow.
- **CSRF Note:** Cookie-authenticated endpoints (`/api/v1/auth/refresh`, `/api/v1/auth/logout`) enforce `Origin`/`Referer` validation plus double-submit `stockwise_csrf_token` / `X-CSRF-Token`.
