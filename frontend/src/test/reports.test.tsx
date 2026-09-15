import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ReportsPage } from "@/pages/ReportsPage";
import { renderWithProviders } from "@/test/testUtils";
import { reportsApi } from "@/api/reports";

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    currencySymbol: "Rs.",
    timezone: "Asia/Kathmandu",
  }),
}));

vi.mock("@/api/reports", () => ({
  reportsApi: {
    sales: vi.fn(),
    inventory: vi.fn(),
    purchases: vi.fn(),
    products: vi.fn(),
    customers: vi.fn(),
    exportReport: vi.fn(),
  },
}));

describe("ReportsPage analytics and exports", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(reportsApi.sales).mockResolvedValue({
      period: {
        preset: "last_30_days",
        start_date: "2026-08-17",
        end_date: "2026-09-15",
        prev_start_date: "2026-07-18",
        prev_end_date: "2026-08-16",
        timezone: "Asia/Kathmandu",
      },
      group_by: "day",
      transactions_count: 12,
      subtotal: "20000.00",
      discounts: "500.00",
      taxes: "2535.00",
      gross_sales: "22035.00",
      accepted_returns: "0.00",
      net_sales: "22035.00",
      average_order_value: "1836.25",
      payments_collected: "20000.00",
      refunds_recorded: "0.00",
      outstanding_receivables: "2035.00",
      time_series: [],
      by_payment_method: [],
      by_payment_status: {},
      top_products_by_quantity: [],
      top_products_by_revenue: [],
      by_category: [],
      by_customer: [],
    });
    vi.mocked(reportsApi.exportReport).mockResolvedValue(
      new Blob(["col1,col2\n1,2"], { type: "text/csv" }),
    );
  });

  it("renders sales KPIs and triggers CSV export", async () => {
    const createObjectURL = vi.fn(() => "blob:mock-url");
    const revokeObjectURL = vi.fn();
    globalThis.URL.createObjectURL = createObjectURL;
    globalThis.URL.revokeObjectURL = revokeObjectURL;

    renderWithProviders(<ReportsPage />);

    expect(await screen.findByText(/12 completed orders/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /export csv/i }));

    await waitFor(() => {
      expect(reportsApi.exportReport).toHaveBeenCalledWith(
        "sales",
        "csv",
        expect.objectContaining({ preset: "last_30_days" }),
      );
    });
  });
});
