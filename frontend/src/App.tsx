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
import { ProfilePage } from "@/pages/auth/ProfilePage";

import { DashboardPage } from "@/pages/DashboardPage";
import { ProductsPage } from "@/pages/ProductsPage";
import { CategoriesPage } from "@/pages/CategoriesPage";
import { SuppliersPage } from "@/pages/SuppliersPage";
import { InventoryPage } from "@/pages/InventoryPage";
import { PurchasesPage } from "@/pages/PurchasesPage";
import { PurchaseDetailPage } from "@/pages/PurchaseDetailPage";
import { SalesPage } from "@/pages/SalesPage";
import { NewSalePage } from "@/pages/NewSalePage";
import { SaleDetailPage } from "@/pages/SaleDetailPage";
import { CustomersPage } from "@/pages/CustomersPage";
import { ReportsPage } from "@/pages/ReportsPage";
import { EmployeesPage } from "@/pages/EmployeesPage";
import { SettingsPage } from "@/pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function AppRoutes() {
  return (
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

          <Route element={<ProtectedRoute requiredPermission="suppliers:manage" />}>
            <Route path="/suppliers" element={<SuppliersPage />} />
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

          <Route element={<ProtectedRoute requiredPermission="reports:read" />}>
            <Route path="/customers" element={<CustomersPage />} />
            <Route path="/reports" element={<ReportsPage />} />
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
