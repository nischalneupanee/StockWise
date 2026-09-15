import React, { Component, Suspense, lazy } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { ToastProvider } from "@/components/shared/ToastProvider";
import { AuthProvider } from "@/hooks/useAuth";
import { AppShell } from "@/layouts/AppShell";
import { ProtectedRoute } from "@/routes/ProtectedRoute";

import { LoginPage } from "@/pages/auth/LoginPage";
import { RegisterBusinessPage } from "@/pages/auth/RegisterBusinessPage";
import { ForgotPasswordPage } from "@/pages/auth/ForgotPasswordPage";
import { ResetPasswordPage } from "@/pages/auth/ResetPasswordPage";

const ProfilePage = lazy(() =>
  import("@/pages/auth/ProfilePage").then((m) => ({ default: m.ProfilePage })),
);
const DashboardPage = lazy(() =>
  import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const ProductsPage = lazy(() =>
  import("@/pages/ProductsPage").then((m) => ({ default: m.ProductsPage })),
);
const CategoriesPage = lazy(() =>
  import("@/pages/CategoriesPage").then((m) => ({ default: m.CategoriesPage })),
);
const SuppliersPage = lazy(() =>
  import("@/pages/SuppliersPage").then((m) => ({ default: m.SuppliersPage })),
);
const SupplierDetailPage = lazy(() =>
  import("@/pages/SupplierDetailPage").then((m) => ({
    default: m.SupplierDetailPage,
  })),
);
const InventoryPage = lazy(() =>
  import("@/pages/InventoryPage").then((m) => ({ default: m.InventoryPage })),
);
const InventoryPlanningPage = lazy(() =>
  import("@/pages/InventoryPlanningPage").then((m) => ({
    default: m.InventoryPlanningPage,
  })),
);
const PurchasesPage = lazy(() =>
  import("@/pages/PurchasesPage").then((m) => ({ default: m.PurchasesPage })),
);
const PurchaseDetailPage = lazy(() =>
  import("@/pages/PurchaseDetailPage").then((m) => ({
    default: m.PurchaseDetailPage,
  })),
);
const SalesPage = lazy(() =>
  import("@/pages/SalesPage").then((m) => ({ default: m.SalesPage })),
);
const NewSalePage = lazy(() =>
  import("@/pages/NewSalePage").then((m) => ({ default: m.NewSalePage })),
);
const SaleDetailPage = lazy(() =>
  import("@/pages/SaleDetailPage").then((m) => ({ default: m.SaleDetailPage })),
);
const CustomersPage = lazy(() =>
  import("@/pages/CustomersPage").then((m) => ({ default: m.CustomersPage })),
);
const CustomerDetailPage = lazy(() =>
  import("@/pages/CustomerDetailPage").then((m) => ({
    default: m.CustomerDetailPage,
  })),
);
const ReportsPage = lazy(() =>
  import("@/pages/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const NotificationsPage = lazy(() =>
  import("@/pages/NotificationsPage").then((m) => ({
    default: m.NotificationsPage,
  })),
);
const EmployeesPage = lazy(() =>
  import("@/pages/EmployeesPage").then((m) => ({ default: m.EmployeesPage })),
);
const SettingsPage = lazy(() =>
  import("@/pages/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
});

function RouteFallback() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center text-sm text-muted-foreground">
      Loading view...
    </div>
  );
}

class RouteErrorBoundary extends Component<
  { children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3 p-6 text-center">
          <h2 className="text-lg font-semibold text-foreground">
            Something went wrong loading this page
          </h2>
          <p className="text-sm text-muted-foreground">
            Try reloading the page or returning to the dashboard.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
          >
            Reload Page
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function AppRoutes() {
  return (
    <RouteErrorBoundary>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          {/* Public Authentication Routes */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register-business" element={<RegisterBusinessPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          {/* Authenticated Application Routes */}
          <Route element={<ProtectedRoute />}>
            <Route element={<AppShell />}>
              <Route index element={<Navigate to="/dashboard" replace />} />

              <Route element={<ProtectedRoute requiredPermission="dashboard:read" />}>
                <Route path="/dashboard" element={<DashboardPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="products:read" />}>
                <Route path="/products" element={<ProductsPage />} />
                <Route path="/categories" element={<CategoriesPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="inventory:read" />}>
                <Route path="/inventory" element={<InventoryPage />} />
              </Route>

              <Route
                element={<ProtectedRoute requiredPermission="inventory_planning:read" />}
              >
                <Route
                  path="/inventory-planning"
                  element={<InventoryPlanningPage />}
                />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="suppliers:manage" />}>
                <Route path="/suppliers" element={<SuppliersPage />} />
                <Route path="/suppliers/:supplierId" element={<SupplierDetailPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="purchases:read" />}>
                <Route path="/purchases" element={<PurchasesPage />} />
                <Route path="/purchases/:purchaseId" element={<PurchaseDetailPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="sales:read" />}>
                <Route path="/sales" element={<SalesPage />} />
                <Route path="/sales/:saleId" element={<SaleDetailPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="sales:create" />}>
                <Route path="/sales/new" element={<NewSalePage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="customers:read" />}>
                <Route path="/customers" element={<CustomersPage />} />
                <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="reports:read" />}>
                <Route path="/reports" element={<ReportsPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="notifications:read" />}>
                <Route path="/notifications" element={<NotificationsPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="employees:manage" />}>
                <Route path="/employees" element={<EmployeesPage />} />
              </Route>

              <Route element={<ProtectedRoute requiredPermission="settings:write" />}>
                <Route path="/settings" element={<SettingsPage />} />
              </Route>

              <Route path="/profile" element={<ProfilePage />} />
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </Suspense>
    </RouteErrorBoundary>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export default App;
