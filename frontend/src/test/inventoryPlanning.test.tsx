import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { categoriesApi } from "@/api/categories";
import { inventoryPlanningApi } from "@/api/inventoryPlanning";
import { suppliersApi } from "@/api/suppliers";
import { ToastProvider } from "@/components/shared/ToastProvider";
import { InventoryPlanningPage } from "@/pages/InventoryPlanningPage";

const mockAuthState = {
  user: {
    id: "u1",
    business_id: "b1",
    email: "admin@example.com",
    full_name: "Admin User",
    role: "admin" as const,
    is_active: true,
    is_initial_admin: true,
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
  },
  isAuthenticated: true,
  isBootstrapping: false,
  login: vi.fn(),
  registerBusiness: vi.fn(),
  logout: vi.fn(),
  refreshSession: vi.fn(),
  can: () => true,
};

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => mockAuthState,
}));

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    currencyCode: "NPR",
    currencySymbol: "Rs.",
    timezone: "Asia/Kathmandu",
    defaultTaxRate: "0.00",
    invoicePrefix: "INV",
    defaultLowStockThreshold: 10,
  }),
}));

function renderPlanning() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={["/inventory-planning"]}>
          <Routes>
            <Route
              path="/inventory-planning"
              element={<InventoryPlanningPage />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("InventoryPlanningPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(categoriesApi, "list").mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 100,
      total_pages: 1,
    });
    vi.spyOn(suppliersApi, "list").mockResolvedValue({
      items: [
        {
          id: "sup-1",
          business_id: "b1",
          name: "Alpha Supply",
          status: "active",
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 100,
      total_pages: 1,
    });
  });

  it("renders KPIs, explains calculation, exports CSV, and creates draft PO", async () => {
    vi.spyOn(inventoryPlanningApi, "overview").mockResolvedValue({
      period_days: 30,
      start_date: "2026-08-18",
      end_date: "2026-09-16",
      total_products_analyzed: 12,
      products_requiring_replenishment: 3,
      critical_stockout_risk_count: 1,
      out_of_stock_count: 1,
      overstocked_count: 2,
      slow_moving_count: 4,
      insufficient_data_count: 2,
      health_distribution: [{ status: "CRITICAL", count: 1 }],
      abc_distribution: [
        {
          abc_class: "A",
          product_count: 2,
          net_sales_value: "15000.00",
          share_pct: "80.00",
        },
      ],
      settings: {
        default_lead_time_days: 7,
        review_period_days: 14,
        safety_stock_days: 3,
        slow_moving_days: 30,
        timezone: "Asia/Kathmandu",
        currency_code: "NPR",
        currency_symbol: "Rs.",
      },
    });
    vi.spyOn(inventoryPlanningApi, "recommendations").mockResolvedValue({
      items: [
        {
          product_id: "p1",
          name: "Fast Kettle",
          sku: "PLN-CRIT",
          unit: "pcs",
          supplier_id: "sup-1",
          supplier_name: "Alpha Supply",
          current_stock: 5,
          min_stock_threshold: 10,
          units_sold: 90,
          avg_daily_demand: "3.00",
          days_with_sales: 10,
          lead_time_days: 5,
          lead_time_source: "Product override",
          safety_stock: 5,
          safety_stock_source: "Product override",
          reorder_point: 20,
          target_stock: 62,
          suggested_quantity: 57,
          estimated_days_remaining: "1.67",
          health_status: "CRITICAL",
          abc_class: "A",
          stockout_risk_reason: "Estimated 1.67d remaining vs 5d lead time.",
          unit_cost: "500.00",
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.spyOn(inventoryPlanningApi, "explanation").mockResolvedValue({
      item: {
        product_id: "p1",
        name: "Fast Kettle",
        sku: "PLN-CRIT",
        unit: "pcs",
        current_stock: 5,
        min_stock_threshold: 10,
        units_sold: 90,
        avg_daily_demand: "3.00",
        days_with_sales: 10,
        lead_time_days: 5,
        lead_time_source: "Product override",
        safety_stock: 5,
        safety_stock_source: "Product override",
        reorder_point: 20,
        target_stock: 62,
        suggested_quantity: 57,
        health_status: "CRITICAL",
        abc_class: "A",
        stockout_risk_reason: "Estimated 1.67d remaining vs 5d lead time.",
        unit_cost: "500.00",
      },
      period_days: 30,
      review_period_days: 14,
      formula_reorder_point: "ceil(3.00 * 5d) + 5 = 20",
      formula_target_stock: "ceil(3.00 * (5d + 14d)) + 5 = 62",
      formula_suggested_qty: "max(0, 62 - 5) = 57",
      assumptions: ["Historical demand window: 30 days (Asia/Kathmandu)."],
    });
    const exportSpy = vi
      .spyOn(inventoryPlanningApi, "exportCsv")
      .mockResolvedValue(new Blob(["SKU,Product\n"], { type: "text/csv" }));
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();

    const draftSpy = vi
      .spyOn(inventoryPlanningApi, "createDraftPurchases")
      .mockResolvedValue({
        created_purchases: [
          {
            purchase_id: "po-1",
            purchase_number: "PO-2026-000010",
            supplier_id: "sup-1",
            supplier_name: "Alpha Supply",
            item_count: 1,
            grand_total: "28500.00",
          },
        ],
      });

    renderPlanning();

    expect(await screen.findByText("Inventory Planning")).toBeInTheDocument();
    expect(await screen.findByText("Fast Kettle")).toBeInTheDocument();

    // Explain dialog
    fireEvent.click(screen.getByRole("button", { name: "Explain PLN-CRIT" }));
    expect(
      await screen.findByText(/ceil\(3\.00 \* 5d\) \+ 5 = 20/),
    ).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });

    // Export CSV
    fireEvent.click(screen.getByRole("button", { name: /Export CSV/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith("recommendations", expect.any(Object));
    });

    // Select item and create draft PO
    fireEvent.click(screen.getByLabelText("Select PLN-CRIT"));
    fireEvent.click(screen.getByRole("button", { name: /Create Draft PO \(1\)/i }));
    fireEvent.click(screen.getByRole("button", { name: "Create Draft PO(s)" }));

    await waitFor(() => {
      expect(draftSpy).toHaveBeenCalledWith({
        notes: undefined,
        items: [{ product_id: "p1", quantity: 57, supplier_id: "sup-1" }],
      });
    });
  });
});
