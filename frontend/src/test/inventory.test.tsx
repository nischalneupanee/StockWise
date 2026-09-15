import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { InventoryPage } from "@/pages/InventoryPage";
import { renderWithProviders } from "@/test/testUtils";
import { inventoryApi } from "@/api/inventory";

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => ({
    can: () => true,
  }),
}));

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    currencySymbol: "Rs.",
    timezone: "Asia/Kathmandu",
  }),
}));

vi.mock("@/api/inventory", () => ({
  inventoryApi: {
    overview: vi.fn(),
    summary: vi.fn(),
    movements: vi.fn(),
    adjustStock: vi.fn(),
  },
}));

describe("InventoryPage stock adjustment", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(inventoryApi.summary).mockResolvedValue({
      total_active_products: 1,
      total_units_in_stock: 10,
      low_stock_count: 0,
      out_of_stock_count: 0,
      inventory_valuation_cost: "5000.00",
      estimated_retail_value: "7500.00",
    });
    vi.mocked(inventoryApi.overview).mockResolvedValue({
      items: [
        {
          product_id: "prod-1",
          name: "Basmati Rice 5kg",
          sku: "RICE-5KG",
          current_stock: 10,
          min_stock_threshold: 3,
          unit: "bag",
          purchase_price: "500.00",
          selling_price: "750.00",
          stock_status: "in_stock",
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.mocked(inventoryApi.movements).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.mocked(inventoryApi.adjustStock).mockResolvedValue({
      id: "mov-1",
      business_id: "b1",
      product_id: "prod-1",
      movement_type: "STOCK_IN",
      quantity_change: 5,
      previous_quantity: 10,
      new_quantity: 15,
      reason: "Stock count correction",
      created_at: "2026-09-15T10:00:00Z",
    });
  });

  it("opens adjust stock dialog and submits movement", async () => {
    renderWithProviders(<InventoryPage />);

    const user = userEvent.setup();
    const adjustBtn = await screen.findByRole("button", { name: /adjust/i });
    await user.click(adjustBtn);

    const qtyInput = await screen.findByLabelText(/quantity/i);
    await user.clear(qtyInput);
    await user.type(qtyInput, "5");

    const reasonInput = screen.getByLabelText(/reason/i);
    await user.type(reasonInput, "Stock count correction");

    const reviewBtn = screen.getByRole("button", { name: /review adjustment/i });
    await user.click(reviewBtn);

    const confirmBtn = await screen.findByRole("button", { name: /confirm adjustment/i });
    await user.click(confirmBtn);

    await waitFor(() => {
      expect(inventoryApi.adjustStock).toHaveBeenCalledTimes(1);
    });
  });
});
