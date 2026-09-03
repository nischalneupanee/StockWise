from app.core.rbac import Permission, RoleName, has_permission


def test_admin_has_all_permissions() -> None:
    for perm in Permission:
        assert has_permission(RoleName.ADMIN, perm) is True


def test_manager_permissions_exclude_admin_only_controls() -> None:
    assert has_permission(RoleName.MANAGER, Permission.PRODUCTS_WRITE) is True
    assert has_permission(RoleName.MANAGER, Permission.SETTINGS_READ) is True
    assert has_permission(RoleName.MANAGER, Permission.EMPLOYEES_MANAGE) is False
    assert has_permission(RoleName.MANAGER, Permission.SETTINGS_WRITE) is False
    assert has_permission(RoleName.MANAGER, Permission.AUDIT_LOGS_READ) is False


def test_staff_permissions_are_strictly_scoped() -> None:
    assert has_permission(RoleName.STAFF, Permission.PRODUCTS_READ) is True
    assert has_permission(RoleName.STAFF, Permission.SALES_CREATE) is True
    assert has_permission(RoleName.STAFF, Permission.EMPLOYEES_MANAGE) is False
    assert has_permission(RoleName.STAFF, Permission.SETTINGS_WRITE) is False
    assert has_permission(RoleName.STAFF, Permission.REPORTS_FINANCIAL) is False


def test_unknown_role_has_no_permissions() -> None:
    assert has_permission("superadmin", Permission.PRODUCTS_READ) is False
