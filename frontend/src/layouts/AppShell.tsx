import React, { useState } from "react";
import {
  BarChart3,
  Bell,
  Boxes,
  Building2,
  ClipboardList,
  FolderTree,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShoppingCart,
  TrendingUp,
  Truck,
  UserCog,
  Users,
  X,
} from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "@/hooks/useAuth";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import { cn } from "@/utils/cn";
import type { AppPermission } from "@/utils/permissions";
import { NotificationBell } from "@/components/shared/NotificationBell";

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  permission?: AppPermission;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: "Overview",
    items: [
      {
        label: "Dashboard",
        to: "/dashboard",
        icon: LayoutDashboard,
        permission: "dashboard:read",
      },
    ],
  },
  {
    title: "Inventory",
    items: [
      {
        label: "Products",
        to: "/products",
        icon: Package,
        permission: "products:read",
      },
      {
        label: "Categories",
        to: "/categories",
        icon: FolderTree,
        permission: "products:read",
      },
      {
        label: "Inventory",
        to: "/inventory",
        icon: Boxes,
        permission: "inventory:read",
      },
      {
        label: "Planning",
        to: "/inventory-planning",
        icon: TrendingUp,
        permission: "inventory_planning:read",
      },
      {
        label: "Suppliers",
        to: "/suppliers",
        icon: Truck,
        permission: "suppliers:manage",
      },
      {
        label: "Purchases",
        to: "/purchases",
        icon: ClipboardList,
        permission: "purchases:read",
      },
    ],
  },
  {
    title: "Sales",
    items: [
      {
        label: "Sales & POS",
        to: "/sales",
        icon: ShoppingCart,
        permission: "sales:read",
      },
      {
        label: "Customers",
        to: "/customers",
        icon: Users,
        permission: "customers:read",
      },
    ],
  },
  {
    title: "Analytics",
    items: [
      {
        label: "Reports",
        to: "/reports",
        icon: BarChart3,
        permission: "reports:read",
      },
      {
        label: "Notifications",
        to: "/notifications",
        icon: Bell,
        permission: "notifications:read",
      },
    ],
  },
  {
    title: "Administration",
    items: [
      {
        label: "Employees",
        to: "/employees",
        icon: UserCog,
        permission: "employees:manage",
      },
      {
        label: "Settings",
        to: "/settings",
        icon: Settings,
        permission: "settings:write",
      },
    ],
  },
];

export function AppShell() {
  const { user, can, logout } = useAuth();
  const { data: settings } = useBusinessSettings();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const renderNav = (onNavigate?: () => void) => (
    <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="Main">
      {NAV_GROUPS.map((group) => {
        const visibleItems = group.items.filter(
          (item) => !item.permission || can(item.permission),
        );
        if (visibleItems.length === 0) return null;
        return (
          <div key={group.title}>
            {!collapsed && (
              <p className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {group.title}
              </p>
            )}
            <div className="space-y-1">
              {visibleItems.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={onNavigate}
                    title={collapsed ? item.label : undefined}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center gap-3 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                        isActive
                          ? "bg-primary/10 text-primary"
                          : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                        collapsed && "justify-center px-2",
                      )
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                );
              })}
            </div>
          </div>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-background">
      {/* Desktop Sidebar */}
      <aside
        className={cn(
          "hidden border-r bg-card transition-all duration-200 md:flex md:flex-col",
          collapsed ? "w-16" : "w-60",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b px-3">
          <Link
            to="/dashboard"
            className={cn(
              "flex items-center gap-2.5 font-bold tracking-tight text-slate-900",
              collapsed && "mx-auto",
            )}
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-white">
              <Boxes className="h-4 w-4" />
            </div>
            {!collapsed && <span className="text-base">StockWise</span>}
          </Link>
          {!collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              aria-label="Collapse sidebar"
              className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )}
        </div>
        {collapsed && (
          <button
            type="button"
            onClick={() => setCollapsed(false)}
            aria-label="Expand sidebar"
            className="mx-auto mt-2 rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        )}
        {renderNav()}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-950/50"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-64 flex-col bg-card shadow-xl">
            <div className="flex h-16 items-center justify-between border-b px-4">
              <span className="font-bold text-slate-900">StockWise</span>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderNav(() => setMobileOpen(false))}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b bg-card px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 md:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Building2 className="hidden h-4 w-4 sm:inline" />
              <span className="font-medium text-foreground">
                {settings?.business_name ?? "StockWise"}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <NotificationBell />
            <Link
              to="/profile"
              className="flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm hover:bg-slate-100"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold uppercase text-primary">
                {user?.full_name.slice(0, 2) ?? "U"}
              </div>
              <div className="hidden text-left sm:block">
                <p className="text-xs font-medium leading-none text-foreground">
                  {user?.full_name}
                </p>
                <p className="mt-0.5 text-[11px] capitalize text-muted-foreground">
                  {user?.role}
                </p>
              </div>
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              aria-label="Sign out"
              className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6">
          <div className="mx-auto max-w-7xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
