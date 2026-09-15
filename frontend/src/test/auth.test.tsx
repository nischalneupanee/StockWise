import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";

import { LoginPage } from "@/pages/auth/LoginPage";
import { ProtectedRoute } from "@/routes/ProtectedRoute";
import { renderWithProviders } from "@/test/testUtils";

const mockUseAuth = vi.fn();

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => mockUseAuth(),
}));

describe("Authentication & Route Protection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("validates login form and calls login on valid submission", async () => {
    const loginFn = vi.fn().mockResolvedValue(undefined);
    mockUseAuth.mockReturnValue({
      user: null,
      isAuthenticated: false,
      isInitializing: false,
      login: loginFn,
      logout: vi.fn(),
      refreshUser: vi.fn(),
      can: () => false,
    });

    renderWithProviders(
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/dashboard" element={<div>Dashboard Home</div>} />
      </Routes>,
      { initialEntries: ["/login"] },
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(loginFn).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText(/email/i), "admin@stockwise.np");
    await user.type(screen.getByLabelText(/password/i), "StrongPass123!");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(loginFn).toHaveBeenCalledWith("admin@stockwise.np", "StrongPass123!");
    });
    expect(await screen.findByText("Dashboard Home")).toBeInTheDocument();
  });

  it("redirects unauthenticated users to /login", () => {
    mockUseAuth.mockReturnValue({
      user: null,
      isAuthenticated: false,
      isInitializing: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      can: () => false,
    });

    renderWithProviders(
      <Routes>
        <Route path="/login" element={<div>Login Screen</div>} />
        <Route element={<ProtectedRoute />}>
          <Route path="/dashboard" element={<div>Secret Dashboard</div>} />
        </Route>
      </Routes>,
      { initialEntries: ["/dashboard"] },
    );

    expect(screen.getByText("Login Screen")).toBeInTheDocument();
    expect(screen.queryByText("Secret Dashboard")).not.toBeInTheDocument();
  });

  it("renders Access Denied when user lacks required permission", () => {
    mockUseAuth.mockReturnValue({
      user: {
        id: "u1",
        business_id: "b1",
        full_name: "Staff User",
        email: "staff@stockwise.np",
        role: "staff",
        is_active: true,
        is_initial_admin: false,
        created_at: "2026-09-01T00:00:00Z",
        updated_at: "2026-09-01T00:00:00Z",
      },
      isAuthenticated: true,
      isInitializing: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      can: () => false,
    });

    renderWithProviders(
      <Routes>
        <Route element={<ProtectedRoute requiredPermission="employees:manage" />}>
          <Route path="/employees" element={<div>Employees Table</div>} />
        </Route>
      </Routes>,
      { initialEntries: ["/employees"] },
    );

    expect(screen.getByText("Access Denied")).toBeInTheDocument();
    expect(screen.queryByText("Employees Table")).not.toBeInTheDocument();
  });
});
