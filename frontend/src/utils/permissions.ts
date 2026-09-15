import type { RoleName } from "@/types";

export type AppPermission =
  | "dashboard:read"
  | "products:read"
  | "products:write"
  | "inventory:read"
  | "inventory:adjust"
  | "inventory:movements:read"
  | "inventory:valuation:read"
  | "suppliers:manage"
  | "purchases:read"
  | "purchases:manage"
  | "sales:read"
  | "sales:create"
  | "sales:cancel_return"
  | "customers:read"
  | "customers:create"
  | "customers:write"
  | "reports:read"
  | "employees:manage"
  | "settings:read"
  | "settings:write";

const ROLE_PERMISSION_MAP: Record<RoleName, Set<AppPermission>> = {
  admin: new Set<AppPermission>([
    "dashboard:read",
    "products:read",
    "products:write",
    "inventory:read",
    "inventory:adjust",
    "inventory:movements:read",
    "inventory:valuation:read",
    "suppliers:manage",
    "purchases:read",
    "purchases:manage",
    "sales:read",
    "sales:create",
    "sales:cancel_return",
    "customers:read",
    "customers:create",
    "customers:write",
    "reports:read",
    "employees:manage",
    "settings:read",
    "settings:write",
  ]),
  manager: new Set<AppPermission>([
    "dashboard:read",
    "products:read",
    "products:write",
    "inventory:read",
    "inventory:adjust",
    "inventory:movements:read",
    "inventory:valuation:read",
    "suppliers:manage",
    "purchases:read",
    "purchases:manage",
    "sales:read",
    "sales:create",
    "sales:cancel_return",
    "customers:read",
    "customers:create",
    "customers:write",
    "reports:read",
    "settings:read",
  ]),
  staff: new Set<AppPermission>([
    "dashboard:read",
    "products:read",
    "inventory:read",
    "sales:read",
    "sales:create",
    "customers:read",
    "customers:create",
    "settings:read",
  ]),
};

export function hasPermission(
  role: RoleName | undefined,
  permission: AppPermission,
): boolean {
  if (!role) return false;
  return ROLE_PERMISSION_MAP[role]?.has(permission) ?? false;
}
