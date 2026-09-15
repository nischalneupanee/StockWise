import { ShieldAlert } from "lucide-react";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/useAuth";
import type { AppPermission } from "@/utils/permissions";

export function ProtectedRoute({
  requiredPermission,
}: {
  requiredPermission?: AppPermission;
}) {
  const { isAuthenticated, isInitializing, can } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <div className="text-sm text-muted-foreground">Loading StockWise...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requiredPermission && !can(requiredPermission)) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center px-4 text-center">
        <div className="mb-3 rounded-full bg-rose-50 p-3 text-rose-600">
          <ShieldAlert className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-semibold text-foreground">Access Denied</h2>
        <p className="mt-1 max-w-md text-sm text-muted-foreground">
          Your role does not have permission to view this page.
        </p>
        <Button
          type="button"
          variant="outline"
          className="mt-4"
          onClick={() => window.history.back()}
        >
          Go Back
        </Button>
      </div>
    );
  }

  return <Outlet />;
}
