# StockWise — Database Schema

## 1. Global Design Conventions

- **Engine:** PostgreSQL 16 with SQLAlchemy 2.0 ORM and Alembic migrations.
- **Primary Keys:** `UUID` (`uuid.uuid4`, server-side or application-generated `UUIDv4`) across all entities to prevent sequential ID enumeration.
- **Timestamps:** All timestamps use `TIMESTAMPTZ` (timezone-aware UTC in storage; formatted per business timezone in presentation). Standard audit columns: `created_at` (`NOT NULL DEFAULT now()`), `updated_at` (`NOT NULL DEFAULT now()`).
- **Monetary Precision:** All prices, costs, discounts, taxes, and totals use `NUMERIC(14, 2)` (never `FLOAT` or `DOUBLE PRECISION`). Percentages (e.g., tax rate) use `NUMERIC(5, 2)`.
- **Quantities:** Stock and line-item quantities use `INTEGER` with `CHECK` constraints (`>= 0` or `> 0` as appropriate).
- **Soft Deletion / Archiving:** Core catalog and party entities (`products`, `categories`, `suppliers`, `customers`, `users`) use status flags or `is_active` rather than hard deletes when referenced by historical financial/inventory records.

---

## 2. Entity Specifications

### 2.1 `businesses`
Stores the registered business profile (single-business deployment).
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `name` | `VARCHAR(150)` | `NOT NULL` | Legal/trade name |
| `email` | `VARCHAR(255)` | `NULL` | Business contact email |
| `phone` | `VARCHAR(30)` | `NULL` | Contact phone |
| `address` | `TEXT` | `NULL` | Business address |
| `logo_url` | `VARCHAR(500)` | `NULL` | Stored logo path |
| `tax_id` | `VARCHAR(50)` | `NULL` | VAT/PAN registration number |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Business active status |
| `singleton_guard` | `BOOLEAN` | `UNIQUE`, `NOT NULL DEFAULT TRUE`, `CHECK (singleton_guard = true)` | Enforces single-business invariant |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.2 `business_settings`
1:1 configuration table for currency, tax, invoicing, and stock defaults.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `UNIQUE`, `NOT NULL`, `ON DELETE CASCADE` | |
| `currency_code` | `VARCHAR(10)` | `NOT NULL DEFAULT 'NPR'` | ISO currency code |
| `currency_symbol` | `VARCHAR(10)` | `NOT NULL DEFAULT 'Rs.'` | Display symbol |
| `timezone` | `VARCHAR(64)` | `NOT NULL DEFAULT 'Asia/Kathmandu'` | IANA timezone |
| `default_tax_rate` | `NUMERIC(5, 2)` | `NOT NULL DEFAULT 0.00`, `CHECK (>= 0 AND <= 100)` | Default % |
| `invoice_prefix` | `VARCHAR(20)` | `NOT NULL DEFAULT 'INV'` | Prefix for invoice numbers |
| `next_invoice_seq` | `INTEGER` | `NOT NULL DEFAULT 1`, `CHECK (>= 1)` | Locked counter for sequential invoices |
| `default_low_stock_threshold` | `INTEGER` | `NOT NULL DEFAULT 10`, `CHECK (>= 0)` | Default for new products |
| `invoice_footer_note` | `TEXT` | `NULL` | Optional printed footer |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.3 `roles`
System-defined RBAC roles (`admin`, `manager`, `staff`).
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `name` | `VARCHAR(30)` | `UNIQUE`, `NOT NULL` | `admin`, `manager`, `staff` |
| `description` | `VARCHAR(255)` | `NULL` | Role summary |

### 2.4 `users`
Employees and business owner accounts.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `role_id` | `UUID` | `FK -> roles.id`, `NOT NULL`, `ON DELETE RESTRICT` | |
| `full_name` | `VARCHAR(120)` | `NOT NULL` | |
| `email` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL` | Indexed, lowercase normalized |
| `phone` | `VARCHAR(30)` | `NULL` | |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Argon2id hash |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Deactivated users blocked |
| `is_initial_admin` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Protects initial admin from removal |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.5 `refresh_tokens`
Tracks issued refresh tokens for rotation and revocation.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `user_id` | `UUID` | `FK -> users.id`, `NOT NULL`, `ON DELETE CASCADE` | Indexed |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | Indexed |
| `family_id` | `UUID` | `NOT NULL` | Indexed token family for reuse revocation |
| `token_hash` | `VARCHAR(64)` | `UNIQUE`, `NOT NULL` | SHA-256 hex digest |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Set on logout/rotation |
| `replaced_by_id` | `UUID` | `FK -> refresh_tokens.id`, `NULL` | Rotation chain |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.6 `password_reset_tokens`
Single-use time-limited password reset tokens.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `user_id` | `UUID` | `FK -> users.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `token_hash` | `VARCHAR(64)` | `UNIQUE`, `NOT NULL` | SHA-256 hex digest |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `used_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.7 `categories`
Product categories.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `name` | `VARCHAR(100)` | `NOT NULL` | `UNIQUE(business_id, name)` |
| `description` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.8 `products`
Core inventory catalog.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `category_id` | `UUID` | `FK -> categories.id`, `NULL`, `ON DELETE RESTRICT` | Indexed |
| `name` | `VARCHAR(200)` | `NOT NULL` | Indexed for search |
| `description` | `TEXT` | `NULL` | |
| `sku` | `VARCHAR(64)` | `NOT NULL` | `UNIQUE(business_id, sku)` |
| `barcode` | `VARCHAR(64)` | `NULL` | Indexed |
| `purchase_price` | `NUMERIC(14, 2)` | `NOT NULL`, `CHECK (>= 0)` | Current cost price |
| `selling_price` | `NUMERIC(14, 2)` | `NOT NULL`, `CHECK (>= 0)` | Current unit price |
| `current_stock` | `INTEGER` | `NOT NULL DEFAULT 0`, `CHECK (>= 0)` | Guarded against negative stock |
| `min_stock_threshold` | `INTEGER` | `NOT NULL DEFAULT 10`, `CHECK (>= 0)` | Low-stock trigger |
| `preferred_supplier_id` | `UUID` | `FK -> suppliers.id`, `NULL`, `ON DELETE SET NULL` | Planning supplier |
| `lead_time_days` | `INTEGER` | `NULL`, `CHECK (>= 0)` | Product lead time override |
| `safety_stock` | `INTEGER` | `NULL`, `CHECK (>= 0)` | Product safety stock override |
| `image_url` | `VARCHAR(500)` | `NULL` | |
| `status` | `VARCHAR(20)` | `NOT NULL DEFAULT 'active'` | `active`, `archived` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.9 `suppliers`
Vendor master records.
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `name` | `VARCHAR(150)` | `NOT NULL` | Indexed |
| `contact_person` | `VARCHAR(120)` | `NULL` | |
| `email` | `VARCHAR(255)` | `NULL` | |
| `phone` | `VARCHAR(30)` | `NULL` | |
| `address` | `TEXT` | `NULL` | |
| `notes` | `TEXT` | `NULL` | |
| `status` | `VARCHAR(20)` | `NOT NULL DEFAULT 'active'` | `active`, `inactive` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.10 `customers`
Customer master records (includes system `Walk-in Customer`).
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `business_id` | `UUID` | `FK -> businesses.id`, `NOT NULL`, `ON DELETE CASCADE` | |
| `name` | `VARCHAR(150)` | `NOT NULL` | Indexed |
| `email` | `VARCHAR(255)` | `NULL` | |
| `phone` | `VARCHAR(30)` | `NULL` | Indexed |
| `address` | `TEXT` | `NULL` | |
| `notes` | `TEXT` | `NULL` | |
| `is_walk_in` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Protected default customer |
| `status` | `VARCHAR(20)` | `NOT NULL DEFAULT 'active'` | `active`, `inactive` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

### 2.11 `purchases` & `purchase_items`
Purchase orders placed with suppliers.
- **`purchases`**: `id (PK)`, `business_id (FK)`, `supplier_id (FK -> suppliers.id, RESTRICT)`, `created_by (FK -> users.id, RESTRICT)`, `purchase_number (VARCHAR(40), UNIQUE)`, `status (draft | ordered | partially_received | received | cancelled)`, `subtotal (NUMERIC(14,2))`, `tax_amount (NUMERIC(14,2))`, `total_amount (NUMERIC(14,2))`, `notes (TEXT)`, `ordered_at (TIMESTAMPTZ)`, `created_at`, `updated_at`.
- **`purchase_items`**: `id (PK)`, `purchase_id (FK -> purchases.id, CASCADE)`, `product_id (FK -> products.id, RESTRICT)`, `quantity_ordered (INTEGER, CHECK > 0)`, `quantity_received (INTEGER, DEFAULT 0, CHECK >= 0 AND <= quantity_ordered)`, `unit_cost (NUMERIC(14,2), CHECK >= 0)`, `line_total (NUMERIC(14,2))`.

### 2.12 `purchase_receipts` & `purchase_receipt_items`
Records each receiving event (supports partial receiving & prevents duplicate receipts).
- **`purchase_receipts`**: `id (PK)`, `purchase_id (FK -> purchases.id, RESTRICT)`, `received_by (FK -> users.id, RESTRICT)`, `idempotency_key (VARCHAR(64), UNIQUE)`, `notes (TEXT)`, `received_at (TIMESTAMPTZ)`.
- **`purchase_receipt_items`**: `id (PK)`, `receipt_id (FK -> purchase_receipts.id, CASCADE)`, `purchase_item_id (FK -> purchase_items.id, RESTRICT)`, `product_id (FK -> products.id, RESTRICT)`, `quantity_received (INTEGER, CHECK > 0)`.

### 2.12b `supplier_payments`, `supplier_payment_allocations`, `supplier_returns`, & `supplier_return_items`
Operational supplier payable tracking and purchase return ledger (not a general ledger).
- **`supplier_payments`**: `id (PK)`, `business_id (FK)`, `supplier_id (FK -> suppliers.id, RESTRICT)`, `payment_number (VARCHAR(40), UNIQUE(business_id, payment_number))`, `payment_date (DATE)`, `amount (NUMERIC(14,2), CHECK > 0)`, `currency_code (VARCHAR(10))`, `payment_method`, `reference_number`, `notes`, `status (POSTED | REVERSED)`, `created_by`, `reversed_by`, `reversed_at`, `reversal_reason`, `created_at`, `updated_at`.
- **`supplier_payment_allocations`**: `id (PK)`, `business_id (FK)`, `payment_id (FK -> supplier_payments.id, CASCADE)`, `purchase_id (FK -> purchases.id, RESTRICT)`, `allocated_amount (NUMERIC(14,2), CHECK > 0)`. `UNIQUE(payment_id, purchase_id)`.
- **`supplier_returns`**: `id (PK)`, `business_id (FK)`, `supplier_id (FK -> suppliers.id, RESTRICT)`, `purchase_id (FK -> purchases.id, RESTRICT)`, `return_number (VARCHAR(40), UNIQUE(business_id, return_number))`, `status (DRAFT | COMPLETED | CANCELLED)`, `credit_status (NOT_APPLICABLE | PENDING_CONFIRMATION | CONFIRMED | PARTIALLY_ACCEPTED | REJECTED)`, `return_date (DATE)`, `expected_credit_amount (NUMERIC(14,2))`, `accepted_credit_amount (NUMERIC(14,2))`, `credit_reason`, `notes`, lifecycle actor/timestamp fields.
- **`supplier_return_items`**: `id (PK)`, `supplier_return_id (FK -> supplier_returns.id, CASCADE)`, `business_id (FK)`, `purchase_item_id (FK -> purchase_items.id, RESTRICT)`, `product_id (FK -> products.id, RESTRICT)`, `product_name_snapshot`, `sku_snapshot`, `quantity (INTEGER > 0)`, `unit_cost_snapshot (NUMERIC(14,2))`, `line_credit_amount (NUMERIC(14,2))`, `reason`. `UNIQUE(supplier_return_id, purchase_item_id)`.

### 2.13 `sales`, `sale_items`, & `payments`
Customer sales, line items, and payment records.
- **`sales`**: `id (PK)`, `business_id (FK)`, `customer_id (FK -> customers.id, RESTRICT)`, `sold_by (FK -> users.id, RESTRICT)`, `invoice_number (VARCHAR(40), UNIQUE, NOT NULL)`, `status (completed | cancelled | partially_returned | returned)`, `payment_status (paid | partial | unpaid | refunded)`, `subtotal (NUMERIC(14,2))`, `discount_amount (NUMERIC(14,2))`, `tax_rate (NUMERIC(5,2))`, `tax_amount (NUMERIC(14,2))`, `total_amount (NUMERIC(14,2))`, `paid_amount (NUMERIC(14,2))`, `notes (TEXT)`, `sold_at (TIMESTAMPTZ, Indexed)`, `created_at`, `updated_at`.
- **`sale_items`**: `id (PK)`, `sale_id (FK -> sales.id, CASCADE)`, `product_id (FK -> products.id, RESTRICT)`, `quantity (INTEGER, CHECK > 0)`, `unit_price (NUMERIC(14,2), CHECK >= 0)`, `unit_cost (NUMERIC(14,2), CHECK >= 0)` *(snapshotted for gross profit)*, `discount_amount (NUMERIC(14,2), DEFAULT 0)`, `line_total (NUMERIC(14,2))`.
- **`payments`**: `id (PK)`, `sale_id (FK -> sales.id, CASCADE)`, `recorded_by (FK -> users.id, RESTRICT)`, `amount (NUMERIC(14,2), CHECK > 0)`, `payment_method (cash | card | bank_transfer | mobile_wallet | credit)`, `reference_note (VARCHAR(150))`, `paid_at (TIMESTAMPTZ)`.

### 2.14 `inventory_movements` & `stock_adjustments`
Immutable ledger of every stock change.
- **`inventory_movements`**: `id (PK)`, `business_id (FK)`, `product_id (FK -> products.id, RESTRICT, Indexed)`, `movement_type (purchase_receive | sale_deduct | sale_cancel | sale_return | adjustment_in | adjustment_out | initial_stock)`, `quantity_delta (INTEGER, NOT NULL)` *(positive or negative)*, `quantity_before (INTEGER, NOT NULL)`, `quantity_after (INTEGER, NOT NULL, CHECK >= 0)`, `reference_type (VARCHAR(40), NULL)`, `reference_id (UUID, NULL)`, `reason (VARCHAR(255), NULL)`, `created_by (FK -> users.id, RESTRICT)`, `created_at (TIMESTAMPTZ, Indexed)`.
- **`stock_adjustments`**: `id (PK)`, `business_id (FK)`, `product_id (FK -> products.id, RESTRICT)`, `adjusted_by (FK -> users.id, RESTRICT)`, `adjustment_type (stock_in | stock_out | correction)`, `quantity_change (INTEGER, NOT NULL)`, `reason (VARCHAR(100), NOT NULL)`, `notes (TEXT, NULL)`, `movement_id (UUID, FK -> inventory_movements.id, UNIQUE)`, `created_at (TIMESTAMPTZ)`.

### 2.15 `returns` & `return_items`
Traceable customer returns and refunds.
- **`returns`**: `id (PK)`, `business_id (FK)`, `sale_id (FK -> sales.id, RESTRICT)`, `processed_by (FK -> users.id, RESTRICT)`, `return_number (VARCHAR(40), UNIQUE)`, `refund_amount (NUMERIC(14,2), CHECK >= 0)`, `refund_method (cash | card | bank_transfer | mobile_wallet | store_credit)`, `reason (TEXT)`, `created_at (TIMESTAMPTZ)`.
- **`return_items`**: `id (PK)`, `return_id (FK -> returns.id, CASCADE)`, `sale_item_id (FK -> sale_items.id, RESTRICT)`, `product_id (FK -> products.id, RESTRICT)`, `quantity_returned (INTEGER, CHECK > 0)`, `condition (good | damaged | expired)`, `restock_eligible (BOOLEAN, NOT NULL)`, `refund_line_amount (NUMERIC(14,2))`.

### 2.16 `notifications`, `notification_email_outbox`, `product_alert_states`, `audit_logs`, & `idempotency_keys`
- **`notifications`**: `id (PK)`, `business_id (FK)`, `recipient_id (FK -> users.id, CASCADE, NOT NULL)`, `product_id (FK -> products.id, SET NULL, NULL)`, `event_type (LOW_STOCK | OUT_OF_STOCK | STOCK_RECOVERED | SYSTEM)`, `title (VARCHAR(200))`, `message (TEXT)`, `previous_stock (INTEGER, NULL)`, `new_stock (INTEGER, NULL)`, `threshold_snapshot (INTEGER, NULL)`, `dedupe_key (VARCHAR(255), NULL)` *(partial unique index `(recipient_id, dedupe_key)` where `dedupe_key IS NOT NULL`)*, `is_read (BOOLEAN, DEFAULT FALSE)`, `read_at (TIMESTAMPTZ, NULL)`, `archived_at (TIMESTAMPTZ, NULL)`, `email_status (NOT_REQUIRED | PENDING | SENT | FAILED)`, `email_sent_at (TIMESTAMPTZ, NULL)`, `email_error (TEXT, NULL)`, `created_at (TIMESTAMPTZ)`.
- **`notification_email_outbox`**: `id (PK)`, `business_id (FK)`, `notification_id (FK -> notifications.id, CASCADE, UNIQUE)`, `status (PENDING | PROCESSING | SENT | FAILED)`, `attempts (INTEGER, DEFAULT 0)`, `max_attempts (INTEGER, DEFAULT 5)`, `next_attempt_at (TIMESTAMPTZ)`, `locked_at (TIMESTAMPTZ, NULL)`, `sent_at (TIMESTAMPTZ, NULL)`, `last_error (VARCHAR(255), NULL)`, `created_at`, `updated_at`. Indexed on `(status, next_attempt_at)`.
- **`product_alert_states`**: `product_id (PK, FK -> products.id, CASCADE)`, `business_id (FK)`, `condition (NORMAL | LOW_STOCK | OUT_OF_STOCK)`, `last_threshold (INTEGER)`, `last_event_key (VARCHAR(120), NULL)`, `updated_at (TIMESTAMPTZ)`.
- **`audit_logs`**: `id (PK)`, `business_id (FK)`, `actor_id (FK -> users.id, SET NULL, NULL)`, `action (VARCHAR(80), Indexed)`, `entity_type (VARCHAR(50), Indexed)`, `entity_id (UUID, NULL)`, `metadata_json (JSONB, NULL)`, `ip_address (VARCHAR(45), NULL)`, `created_at (TIMESTAMPTZ, Indexed)`.
- **`idempotency_keys`**: `id (PK)`, `business_id (FK)`, `idempotency_key (VARCHAR(64), NOT NULL)`, `endpoint (VARCHAR(120), NOT NULL)`, `request_hash (VARCHAR(64), NOT NULL)`, `response_status (INTEGER, NOT NULL)`, `response_body (JSONB, NOT NULL)`, `created_at (TIMESTAMPTZ)`. `UNIQUE(business_id, endpoint, idempotency_key)`.
