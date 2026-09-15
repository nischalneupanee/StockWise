import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";

import { NewSalePage } from "@/pages/NewSalePage";
import { renderWithProviders } from "@/test/testUtils";
import { productsApi } from "@/api/products";
import { customersApi } from "@/api/customers";
import { salesApi } from "@/api/sales";

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    currencySymbol: "Rs.",
    currencyCode: "NPR",
    timezone: "Asia/Kathmandu",
    defaultTaxRate: "13.00",
    invoicePrefix: "INV",
    lowStockThreshold: 5,
    settings: undefined,
  }),
}));

vi.mock("@/api/customers", () => ({
  customersApi: {
    list: vi.fn(),
  },
}));

vi.mock("@/api/products", () => ({
  productsApi: {
    list: vi.fn(),
  },
}));

vi.mock("@/api/sales", () => ({
  salesApi: {
    createDraft: vi.fn(),
    complete: vi.fn(),
  },
}));

describe("NewSalePage POS workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(customersApi.list).mockResolvedValue({
      items: [
        {
          id: "cust-1",
          business_id: "b1",
          name: "Ramesh Adhikari",
          phone: "9801234567",
          is_walk_in: false,
          status: "active",
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
      total_pages: 1,
    });
    vi.mocked(productsApi.list).mockResolvedValue({
      items: [
        {
          id: "prod-1",
          business_id: "b1",
          name: "Basmati Rice 5kg",
          sku: "RICE-5KG",
          purchase_price: "800.00",
          selling_price: "1000.00",
          current_stock: 15,
          min_stock_threshold: 5,
          unit: "bag",
          status: "active",
          stock_status: "in_stock",
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
  });

  it("adds product to cart, calculates tax & total, and completes sale", async () => {
    vi.mocked(salesApi.createDraft).mockResolvedValue({
      id: "sale-123",
      business_id: "b1",
      status: "DRAFT",
      payment_status: "UNPAID",
      subtotal: "1000.00",
      discount_amount: "0.00",
      tax_rate: "13.00",
      tax_amount: "130.00",
      grand_total: "1130.00",
      amount_paid: "0.00",
      amount_refunded: "0.00",
      outstanding_balance: "1130.00",
      created_by: "u1",
      created_at: "2026-09-15T10:00:00Z",
      updated_at: "2026-09-15T10:00:00Z",
      items: [],
    });
    vi.mocked(salesApi.complete).mockResolvedValue({
      id: "sale-123",
      business_id: "b1",
      invoice_number: "INV-2026-000001",
      status: "COMPLETED",
      payment_status: "PAID",
      subtotal: "1000.00",
      discount_amount: "0.00",
      tax_rate: "13.00",
      tax_amount: "130.00",
      grand_total: "1130.00",
      amount_paid: "1130.00",
      amount_refunded: "0.00",
      outstanding_balance: "0.00",
      created_by: "u1",
      created_at: "2026-09-15T10:00:00Z",
      updated_at: "2026-09-15T10:00:00Z",
      items: [],
    });

    renderWithProviders(
      <Routes>
        <Route path="/sales/new" element={<NewSalePage />} />
        <Route path="/sales/:id" element={<div>Sale Invoice Page</div>} />
      </Routes>,
      { initialEntries: ["/sales/new"] },
    );

    const user = userEvent.setup();
    const productCard = await screen.findByText("Basmati Rice 5kg");
    await user.click(productCard);

    expect(await screen.findByText(/Rs\.?\s*1,130\.00/)).toBeInTheDocument();

    const completeBtn = screen.getByRole("button", { name: /complete sale/i });
    await user.click(completeBtn);

    await waitFor(() => {
      expect(salesApi.createDraft).toHaveBeenCalledTimes(1);
      expect(salesApi.complete).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("Sale Invoice Page")).toBeInTheDocument();
  });
});
