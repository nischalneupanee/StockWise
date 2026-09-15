import { describe, it, expect, vi, beforeEach } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";

import { CustomersPage } from "@/pages/CustomersPage";
import { CustomerDetailPage } from "@/pages/CustomerDetailPage";
import { renderWithProviders } from "@/test/testUtils";
import { customersApi } from "@/api/customers";

const mockCan = vi.fn();

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => ({
    can: mockCan,
  }),
}));

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    currencyCode: "NPR",
    currencySymbol: "Rs.",
    timezone: "Asia/Kathmandu",
  }),
}));

vi.mock("@/api/customers", () => ({
  customersApi: {
    list: vi.fn(),
    get: vi.fn(),
    history: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    updateStatus: vi.fn(),
    archive: vi.fn(),
  },
}));

describe("Customers Management UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockCan.mockReturnValue(true);
    vi.mocked(customersApi.list).mockResolvedValue({
      items: [
        {
          id: "cust-walkin",
          business_id: "b1",
          name: "Walk-in Customer",
          is_walk_in: true,
          status: "active",
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        },
        {
          id: "cust-1",
          business_id: "b1",
          name: "Ramesh Adhikari",
          email: "ramesh@example.com",
          phone: "+977 9801234567",
          is_walk_in: false,
          status: "active",
          created_at: "2026-09-10T00:00:00Z",
          updated_at: "2026-09-10T00:00:00Z",
        },
      ],
      total: 2,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.mocked(customersApi.create).mockResolvedValue({
      id: "cust-2",
      business_id: "b1",
      name: "Sita Gurung",
      phone: "9841000001",
      is_walk_in: false,
      status: "active",
      created_at: "2026-09-15T00:00:00Z",
      updated_at: "2026-09-15T00:00:00Z",
    });
  });

  it("renders directory and creates a new customer", async () => {
    renderWithProviders(<CustomersPage />);

    expect(await screen.findByText("Ramesh Adhikari")).toBeInTheDocument();
    expect(screen.getByText("Walk-in Customer")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /add customer/i }));

    await user.type(screen.getByLabelText(/full name/i), "Sita Gurung");
    await user.type(screen.getByLabelText(/phone/i), "9841000001");
    await user.click(screen.getByRole("button", { name: /create customer/i }));

    await waitFor(() => {
      expect(customersApi.create).toHaveBeenCalledWith(
        expect.objectContaining({ name: "Sita Gurung", phone: "9841000001" }),
      );
    });
  });

  it("renders CustomerDetailPage with stats for Manager/Admin and hides financial stats for Staff", async () => {
    vi.mocked(customersApi.get).mockResolvedValue({
      id: "cust-1",
      business_id: "b1",
      name: "Ramesh Adhikari",
      email: "ramesh@example.com",
      phone: "+977 9801234567",
      is_walk_in: false,
      status: "active",
      created_at: "2026-09-10T00:00:00Z",
      updated_at: "2026-09-10T00:00:00Z",
    });
    vi.mocked(customersApi.history).mockResolvedValue({
      customer: {
        id: "cust-1",
        business_id: "b1",
        name: "Ramesh Adhikari",
        is_walk_in: false,
        status: "active",
        created_at: "2026-09-10T00:00:00Z",
        updated_at: "2026-09-10T00:00:00Z",
      },
      statistics: {
        total_completed_sales: 3,
        gross_sales_total: "3000.00",
        accepted_returns_total: "0.00",
        net_sales_total: "3000.00",
        average_order_value: "1000.00",
        payments_collected_total: "2500.00",
        refunds_recorded_total: "0.00",
        outstanding_balance_total: "500.00",
        last_purchase_at: "2026-09-15T10:00:00Z",
      },
      recent_sales: {
        items: [],
        total: 0,
        page: 1,
        page_size: 15,
        total_pages: 1,
      },
    });

    // Admin/Manager view
    renderWithProviders(
      <Routes>
        <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
      </Routes>,
      { initialEntries: ["/customers/cust-1"] },
    );

    expect(await screen.findByText("Ramesh Adhikari")).toBeInTheDocument();
    expect(await screen.findByText("Completed Orders")).toBeInTheDocument();
    expect(screen.getAllByText(/3,000\.00/).length).toBeGreaterThanOrEqual(1);

    // Staff view (lacks reports:read and customers:write)
    cleanup();
    mockCan.mockImplementation((perm: string) => perm === "customers:read");
    renderWithProviders(
      <Routes>
        <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
      </Routes>,
      { initialEntries: ["/customers/cust-1"] },
    );

    expect(await screen.findByText("ramesh@example.com")).toBeInTheDocument();
    expect(screen.queryByText("Purchase & Invoice History")).not.toBeInTheDocument();
  });
});
