import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";

import { PurchaseDetailPage } from "@/pages/PurchaseDetailPage";
import { renderWithProviders } from "@/test/testUtils";
import { purchasesApi } from "@/api/purchases";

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

vi.mock("@/api/purchases", () => ({
  purchasesApi: {
    get: vi.fn(),
    listReceipts: vi.fn(),
    order: vi.fn(),
    cancel: vi.fn(),
    receive: vi.fn(),
  },
}));

describe("PurchaseDetailPage goods receiving", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(purchasesApi.get).mockResolvedValue({
      id: "po-1",
      business_id: "b1",
      supplier_id: "sup-1",
      supplier_name: "Himalayan Traders",
      purchase_number: "PO-2026-000001",
      status: "ORDERED",
      order_date: "2026-09-14",
      subtotal: "10000.00",
      discount_amount: "0.00",
      tax_amount: "0.00",
      grand_total: "10000.00",
      created_by: "u1",
      created_at: "2026-09-14T10:00:00Z",
      updated_at: "2026-09-14T10:00:00Z",
      items: [
        {
          id: "poi-1",
          product_id: "prod-1",
          product_name_snapshot: "Basmati Rice 5kg",
          sku_snapshot: "RICE-5KG",
          ordered_quantity: 20,
          received_quantity: 0,
          outstanding_quantity: 20,
          unit_cost: "500.00",
          line_subtotal: "10000.00",
          line_total: "10000.00",
        },
      ],
    });
    vi.mocked(purchasesApi.listReceipts).mockResolvedValue([]);
    vi.mocked(purchasesApi.receive).mockResolvedValue({
      id: "rcp-1",
      business_id: "b1",
      purchase_id: "po-1",
      receipt_number: "RCP-2026-000001",
      received_date: "2026-09-15",
      received_by: "u1",
      total_received_value: "6000.00",
      created_at: "2026-09-15T10:00:00Z",
      items: [],
    });
  });

  it("opens Receive Goods dialog and submits partial receipt", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/purchases/:purchaseId" element={<PurchaseDetailPage />} />
      </Routes>,
      { initialEntries: ["/purchases/po-1"] },
    );

    const user = userEvent.setup();
    const receiveBtn = await screen.findByRole("button", { name: /receive goods/i });
    await user.click(receiveBtn);

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    const submitBtn = screen.getByRole("button", { name: /confirm receipt/i });
    await user.click(submitBtn);

    await waitFor(() => {
      expect(purchasesApi.receive).toHaveBeenCalledTimes(1);
    });
  });
});
