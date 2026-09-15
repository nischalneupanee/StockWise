from enum import StrEnum


class RoleName(StrEnum):
    """Canonical system role names persisted in the roles table."""

    ADMIN = "admin"
    MANAGER = "manager"
    STAFF = "staff"


class Permission(StrEnum):
    """Granular backend permissions mapped to roles."""

    EMPLOYEES_MANAGE = "employees:manage"
    SETTINGS_READ = "settings:read"
    SETTINGS_WRITE = "settings:write"
    AUDIT_LOGS_READ = "audit_logs:read"
    PRODUCTS_READ = "products:read"
    PRODUCTS_WRITE = "products:write"
    INVENTORY_READ = "inventory:read"
    INVENTORY_ADJUST = "inventory:adjust"
    INVENTORY_MOVEMENTS_READ = "inventory:movements:read"
    INVENTORY_VALUATION_READ = "inventory:valuation:read"
    INVENTORY_PLANNING_READ = "inventory_planning:read"
    INVENTORY_PLANNING_MANAGE = "inventory_planning:manage"
    SUPPLIERS_MANAGE = "suppliers:manage"
    SUPPLIER_PAYMENTS_READ = "supplier_payments:read"
    SUPPLIER_PAYMENTS_CREATE = "supplier_payments:create"
    SUPPLIER_PAYMENTS_REVERSE = "supplier_payments:reverse"
    SUPPLIER_RETURNS_READ = "supplier_returns:read"
    SUPPLIER_RETURNS_MANAGE = "supplier_returns:manage"
    SUPPLIER_CREDITS_CONFIRM = "supplier_credits:confirm"
    PURCHASES_READ = "purchases:read"
    PURCHASES_CREATE = "purchases:create"
    PURCHASES_UPDATE = "purchases:update"
    PURCHASES_ORDER = "purchases:order"
    PURCHASES_RECEIVE = "purchases:receive"
    PURCHASES_CANCEL = "purchases:cancel"
    PURCHASES_SUMMARY_READ = "purchases:summary:read"
    PURCHASES_MANAGE = "purchases:manage"
    CUSTOMERS_READ = "customers:read"
    CUSTOMERS_CREATE = "customers:create"
    CUSTOMERS_WRITE = "customers:write"
    SALES_READ = "sales:read"
    SALES_CREATE = "sales:create"
    SALES_UPDATE = "sales:update"
    SALES_COMPLETE = "sales:complete"
    SALES_CANCEL = "sales:cancel"
    SALES_CANCEL_RETURN = "sales:cancel_return"
    SALES_SUMMARY_READ = "sales:summary:read"
    PAYMENTS_READ = "payments:read"
    PAYMENTS_CREATE = "payments:create"
    RETURNS_READ = "returns:read"
    RETURNS_CREATE = "returns:create"
    REFUNDS_READ = "refunds:read"
    REFUNDS_CREATE = "refunds:create"
    INVOICES_READ = "invoices:read"
    REPORTS_OPERATIONAL = "reports:operational"
    REPORTS_FINANCIAL = "reports:financial"
    DASHBOARD_READ = "dashboard:read"
    REPORTS_SALES_READ = "reports:sales:read"
    REPORTS_INVENTORY_READ = "reports:inventory:read"
    REPORTS_PURCHASES_READ = "reports:purchases:read"
    REPORTS_PRODUCTS_READ = "reports:products:read"
    REPORTS_CUSTOMERS_READ = "reports:customers:read"
    REPORTS_EXPORT = "reports:export"
    NOTIFICATIONS_READ = "notifications:read"
    NOTIFICATIONS_WRITE = "notifications:write"


ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.ADMIN: "Business owner or system administrator with full access.",
    RoleName.MANAGER: "Operations manager for inventory, purchasing, sales, and reports.",
    RoleName.STAFF: "Frontline associate for sales and basic customer operations.",
}


ROLE_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.ADMIN: frozenset(Permission),
    RoleName.MANAGER: frozenset(
        {
            Permission.SETTINGS_READ,
            Permission.PRODUCTS_READ,
            Permission.PRODUCTS_WRITE,
            Permission.INVENTORY_READ,
            Permission.INVENTORY_ADJUST,
            Permission.INVENTORY_MOVEMENTS_READ,
            Permission.INVENTORY_VALUATION_READ,
            Permission.INVENTORY_PLANNING_READ,
            Permission.INVENTORY_PLANNING_MANAGE,
            Permission.SUPPLIERS_MANAGE,
            Permission.SUPPLIER_PAYMENTS_READ,
            Permission.SUPPLIER_PAYMENTS_CREATE,
            Permission.SUPPLIER_PAYMENTS_REVERSE,
            Permission.SUPPLIER_RETURNS_READ,
            Permission.SUPPLIER_RETURNS_MANAGE,
            Permission.SUPPLIER_CREDITS_CONFIRM,
            Permission.PURCHASES_READ,
            Permission.PURCHASES_CREATE,
            Permission.PURCHASES_UPDATE,
            Permission.PURCHASES_ORDER,
            Permission.PURCHASES_RECEIVE,
            Permission.PURCHASES_CANCEL,
            Permission.PURCHASES_SUMMARY_READ,
            Permission.PURCHASES_MANAGE,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_CREATE,
            Permission.CUSTOMERS_WRITE,
            Permission.SALES_READ,
            Permission.SALES_CREATE,
            Permission.SALES_UPDATE,
            Permission.SALES_COMPLETE,
            Permission.SALES_CANCEL,
            Permission.SALES_CANCEL_RETURN,
            Permission.SALES_SUMMARY_READ,
            Permission.PAYMENTS_READ,
            Permission.PAYMENTS_CREATE,
            Permission.RETURNS_READ,
            Permission.RETURNS_CREATE,
            Permission.REFUNDS_READ,
            Permission.REFUNDS_CREATE,
            Permission.INVOICES_READ,
            Permission.REPORTS_OPERATIONAL,
            Permission.REPORTS_FINANCIAL,
            Permission.DASHBOARD_READ,
            Permission.REPORTS_SALES_READ,
            Permission.REPORTS_INVENTORY_READ,
            Permission.REPORTS_PURCHASES_READ,
            Permission.REPORTS_PRODUCTS_READ,
            Permission.REPORTS_CUSTOMERS_READ,
            Permission.REPORTS_EXPORT,
            Permission.NOTIFICATIONS_READ,
            Permission.NOTIFICATIONS_WRITE,
        }
    ),
    RoleName.STAFF: frozenset(
        {
            Permission.SETTINGS_READ,
            Permission.PRODUCTS_READ,
            Permission.INVENTORY_READ,
            Permission.CUSTOMERS_READ,
            Permission.CUSTOMERS_CREATE,
            Permission.SALES_READ,
            Permission.SALES_CREATE,
            Permission.SALES_UPDATE,
            Permission.SALES_COMPLETE,
            Permission.PAYMENTS_READ,
            Permission.PAYMENTS_CREATE,
            Permission.INVOICES_READ,
            Permission.DASHBOARD_READ,
        }
    ),
}


def has_permission(role_name: str, permission: Permission) -> bool:
    """Return True if the given role grants the requested permission."""
    try:
        role_enum = RoleName(role_name)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(role_enum, frozenset())
