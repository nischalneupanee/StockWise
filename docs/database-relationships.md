# StockWise — Database Relationships & Integrity Design

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    BUSINESS ||--|| BUSINESS_SETTING : configures
    BUSINESS ||--o{ USER : employs
    ROLE ||--o{ USER : assigns
    USER ||--o{ REFRESH_TOKEN : owns
    USER ||--o{ PASSWORD_RESET_TOKEN : requests

    BUSINESS ||--o{ CATEGORY : organizes
    CATEGORY ||--o{ PRODUCT : classifies
    BUSINESS ||--o{ SUPPLIER : sources_from
    BUSINESS ||--o{ CUSTOMER : serves

    SUPPLIER ||--o{ PURCHASE : fulfills
    PURCHASE ||--|{ PURCHASE_ITEM : contains
    PRODUCT ||--o{ PURCHASE_ITEM : ordered_in
    PURCHASE ||--o{ PURCHASE_RECEIPT : receives
    PURCHASE_RECEIPT ||--|{ PURCHASE_RECEIPT_ITEM : logs

    CUSTOMER ||--o{ SALE : places
    SALE ||--|{ SALE_ITEM : contains
    PRODUCT ||--o{ SALE_ITEM : sold_in
    SALE ||--o{ PAYMENT : settled_by

    SALE ||--o{ RETURN : has
    RETURN ||--|{ RETURN_ITEM : includes
    SALE_ITEM ||--o{ RETURN_ITEM : references

    PRODUCT ||--o{ INVENTORY_MOVEMENT : tracks
    PRODUCT ||--o{ STOCK_ADJUSTMENT : adjusted_by
    STOCK_ADJUSTMENT ||--|| INVENTORY_MOVEMENT : records

    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ AUDIT_LOG : performs
```

---

## 2. Deletion & Referential Integrity Strategy

| Relationship | Delete Behavior | Rationale |
| :--- | :--- | :--- |
| `categories -> products` | `ON DELETE RESTRICT` | Prevents deleting a category that still has products assigned; forces explicit reassignment first. |
| `products -> sale_items / purchase_items / inventory_movements` | `ON DELETE RESTRICT` | Protects historical financial and inventory audit trails; products are archived (`status = 'archived'`) instead of deleted. |
| `suppliers -> purchases` | `ON DELETE RESTRICT` | Preserves historical purchase orders; suppliers are marked `inactive` instead of deleted. |
| `customers -> sales` | `ON DELETE RESTRICT` | Preserves invoice history; customers are marked `inactive` instead of deleted. |
| `purchases -> purchase_items` | `ON DELETE CASCADE` | Line items have no independent existence outside their parent purchase order. |
| `sales -> sale_items / payments` | `ON DELETE CASCADE` | Line items and payment records belong strictly to the parent sale (though completed sales are cancelled, not deleted). |
| `users -> refresh_tokens` | `ON DELETE CASCADE` | Deleting/cleaning up a user removes active session tokens. |
| `users -> audit_logs` | `ON DELETE SET NULL` | Audit logs must survive even if a user record is ever removed. |

---

## 3. Indexing Strategy

- **Lookup & Uniqueness:** Unique composite indexes on `(business_id, sku)` for `products`, `(business_id, name)` for `categories`, and `(business_id, endpoint, idempotency_key)` for `idempotency_keys`.
- **Search & Filtering:** B-Tree indexes on `products.name`, `products.barcode`, `products.status`, `sales.sold_at`, `sales.invoice_number`, `purchases.status`, `inventory_movements.created_at`, and `audit_logs.created_at`.
- **Foreign Keys:** Explicit indexes on all foreign key columns (`category_id`, `supplier_id`, `customer_id`, `product_id`, `sale_id`, `purchase_id`) to avoid sequential scans on joins and `RESTRICT` checks.
