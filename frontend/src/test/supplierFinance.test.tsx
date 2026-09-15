import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { purchasesApi } from "@/api/purchases";
import { supplierFinanceApi } from "@/api/supplierFinance";
import { suppliersApi } from "@/api/suppliers";
import { ToastProvider } from "@/components/shared/ToastProvider";
import { PurchaseDetailPage } from "@/pages/PurchaseDetailPage";
import { SupplierDetailPage } from "@/pages/SupplierDetailPage";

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

function renderWithQuery(ui: React.ReactElement, initialEntries: string[]) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("SupplierDetailPage and PurchaseDetailPage financial workflows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders supplier KPIs, statement entries, and submits allocated payment", async () => {
    vi.spyOn(suppliersApi, "get").mockResolvedValue({
      id: "sup-1",
      business_id: "b1",
      name: "Everest Traders",
      contact_person: "Ram Thapa",
      email: "ram@everest.np",
      phone: "9800000000",
      status: "active",
      created_at: "2026-09-01T00:00:00Z",
      updated_at: "2026-09-01T00:00:00Z",
    });
    vi.spyOn(supplierFinanceApi, "getSupplierSummary").mockResolvedValue({
      supplier_id: "sup-1",
      supplier_name: "Everest Traders",
      currency_code: "NPR",
      gross_received_purchase_value: "5000.00",
      accepted_supplier_credits: "500.00",
      pending_expected_credits: "0.00",
      net_purchase_liability: "4500.00",
      payments_made: "1500.00",
      outstanding_payable: "3000.00",
      purchase_count: 1,
      last_purchase_date: "2026-09-01",
      last_payment_date: "2026-09-02",
    });
    vi.spyOn(purchasesApi, "supplierHistory").mockResolvedValue({
      items: [
        {
          id: "po-1",
          business_id: "b1",
          supplier_id: "sup-1",
          supplier_name: "Everest Traders",
          purchase_number: "PO-2026-000001",
          status: "RECEIVED",
          order_date: "2026-09-01",
          grand_total: "5000.00",
          created_at: "2026-09-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
      total_pages: 1,
    });
    vi.spyOn(supplierFinanceApi, "listPayments").mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 50,
      total_pages: 1,
    });
    vi.spyOn(supplierFinanceApi, "listReturns").mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 50,
      total_pages: 1,
    });
    vi.spyOn(supplierFinanceApi, "getSupplierStatement").mockResolvedValue({
      supplier_id: "sup-1",
      supplier_name: "Everest Traders",
      currency_code: "NPR",
      opening_balance: "0.00",
      closing_balance: "3000.00",
      items: [
        {
          entry_date: "2026-09-01",
          created_at: "2026-09-01T00:00:00Z",
          entry_type: "PURCHASE_RECEIPT",
          reference_id: "po-1",
          reference_number: "GRN-2026-000001",
          description: "Goods received against PO-2026-000001",
          direction: "INCREASE",
          amount: "5000.00",
          running_balance: "5000.00",
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.spyOn(supplierFinanceApi, "getPurchaseSummary").mockResolvedValue({
      purchase_id: "po-1",
      purchase_number: "PO-2026-000001",
      supplier_id: "sup-1",
      supplier_name: "Everest Traders",
      purchase_status: "RECEIVED",
      financial_status: "PARTIALLY_PAID",
      ordered_quantity: 10,
      received_quantity: 10,
      returned_quantity: 0,
      net_received_quantity: 10,
      received_purchase_value: "5000.00",
      accepted_supplier_credits: "500.00",
      pending_expected_credits: "0.00",
      net_purchase_liability: "4500.00",
      payments_allocated: "1500.00",
      outstanding_payable: "3000.00",
      items: [],
    });
    const createPaySpy = vi
      .spyOn(supplierFinanceApi, "createPayment")
      .mockResolvedValue({
        id: "pay-1",
        business_id: "b1",
        supplier_id: "sup-1",
        payment_number: "SP-2026-000001",
        payment_date: "2026-09-05",
        amount: "1000.00",
        currency_code: "NPR",
        payment_method: "bank_transfer",
        status: "POSTED",
        created_by: "u1",
        created_at: "2026-09-05T00:00:00Z",
        updated_at: "2026-09-05T00:00:00Z",
        allocations: [],
      });

    const exportSpy = vi
      .spyOn(supplierFinanceApi, "exportStatement")
      .mockResolvedValue(new Blob(["Date,Reference\n"], { type: "text/csv" }));
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();

    renderWithQuery(
      <Routes>
        <Route path="/suppliers/:supplierId" element={<SupplierDetailPage />} />
      </Routes>,
      ["/suppliers/sup-1"],
    );

    expect(await screen.findByText("Everest Traders")).toBeInTheDocument();
    expect(screen.getByText("Received Purchase Value")).toBeInTheDocument();
    expect(screen.getByText("Outstanding Payable")).toBeInTheDocument();

    // Switch to Statement tab and test CSV/PDF export actions
    fireEvent.click(screen.getByRole("button", { name: "Financial Statement" }));
    expect(await screen.findByText("GRN-2026-000001")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Export CSV/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith("sup-1", "csv", {
        start_date: undefined,
        end_date: undefined,
      });
    });

    fireEvent.click(screen.getByRole("button", { name: /Export PDF/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith("sup-1", "pdf", {
        start_date: undefined,
        end_date: undefined,
      });
    });

    // Open Record Payment dialog and allocate 1000.00
    fireEvent.click(screen.getByRole("button", { name: /Record Payment/i }));
    const allocInput = await screen.findByPlaceholderText("0.00");
    fireEvent.change(allocInput, { target: { value: "1000" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Payment" }));

    await waitFor(() => {
      expect(createPaySpy).toHaveBeenCalledTimes(1);
    });
  });

  it("renders Purchase Financial Summary and completes a supplier return", async () => {
    vi.spyOn(purchasesApi, "get").mockResolvedValue({
      id: "po-1",
      business_id: "b1",
      supplier_id: "sup-1",
      supplier_name: "Everest Traders",
      purchase_number: "PO-2026-000001",
      status: "RECEIVED",
      order_date: "2026-09-01",
      subtotal: "5000.00",
      discount_amount: "0.00",
      tax_amount: "0.00",
      grand_total: "5000.00",
      created_by: "u1",
      created_at: "2026-09-01T00:00:00Z",
      updated_at: "2026-09-01T00:00:00Z",
      items: [
        {
          id: "poi-1",
          product_id: "p1",
          product_name_snapshot: "Arabica Coffee",
          sku_snapshot: "COF-1",
          ordered_quantity: 10,
          received_quantity: 10,
          outstanding_quantity: 0,
          unit_cost: "500.00",
          line_subtotal: "5000.00",
          line_total: "5000.00",
        },
      ],
    });
    vi.spyOn(purchasesApi, "listReceipts").mockResolvedValue([]);
    vi.spyOn(supplierFinanceApi, "getPurchaseSummary").mockResolvedValue({
      purchase_id: "po-1",
      purchase_number: "PO-2026-000001",
      supplier_id: "sup-1",
      supplier_name: "Everest Traders",
      purchase_status: "RECEIVED",
      financial_status: "PARTIALLY_PAID",
      ordered_quantity: 10,
      received_quantity: 10,
      returned_quantity: 0,
      net_received_quantity: 10,
      received_purchase_value: "5000.00",
      accepted_supplier_credits: "0.00",
      pending_expected_credits: "0.00",
      net_purchase_liability: "5000.00",
      payments_allocated: "2000.00",
      outstanding_payable: "3000.00",
      items: [
        {
          purchase_item_id: "poi-1",
          product_id: "p1",
          product_name_snapshot: "Arabica Coffee",
          sku_snapshot: "COF-1",
          ordered_quantity: 10,
          received_quantity: 10,
          returned_quantity: 0,
          net_received_quantity: 10,
          returnable_quantity: 10,
          available_stock: 8,
          unit_cost: "500.00",
          received_value: "5000.00",
        },
      ],
    });
    const draftSpy = vi
      .spyOn(supplierFinanceApi, "createReturnDraft")
      .mockResolvedValue({
        id: "sr-1",
        business_id: "b1",
        supplier_id: "sup-1",
        purchase_id: "po-1",
        return_number: "SR-2026-000001",
        status: "DRAFT",
        credit_status: "NOT_APPLICABLE",
        return_date: "2026-09-02",
        expected_credit_amount: "1000.00",
        accepted_credit_amount: "0.00",
        created_by: "u1",
        created_at: "2026-09-02T00:00:00Z",
        updated_at: "2026-09-02T00:00:00Z",
        items: [],
      });
    const completeSpy = vi
      .spyOn(supplierFinanceApi, "completeReturn")
      .mockResolvedValue({
        id: "sr-1",
        business_id: "b1",
        supplier_id: "sup-1",
        purchase_id: "po-1",
        return_number: "SR-2026-000001",
        status: "COMPLETED",
        credit_status: "PENDING_CONFIRMATION",
        return_date: "2026-09-02",
        expected_credit_amount: "1000.00",
        accepted_credit_amount: "0.00",
        created_by: "u1",
        created_at: "2026-09-02T00:00:00Z",
        updated_at: "2026-09-02T00:00:00Z",
        items: [],
      });

    renderWithQuery(
      <Routes>
        <Route path="/purchases/:purchaseId" element={<PurchaseDetailPage />} />
      </Routes>,
      ["/purchases/po-1"],
    );

    expect(await screen.findByText("Purchase Financial Summary")).toBeInTheDocument();
    expect(screen.getByText(/partially paid/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Return to Supplier/i }));
    const qtyInputs = await screen.findAllByRole("spinbutton");
    fireEvent.change(qtyInputs[0], { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Complete Return" }));

    await waitFor(() => {
      expect(draftSpy).toHaveBeenCalledTimes(1);
      expect(completeSpy).toHaveBeenCalledTimes(1);
    });
  });
});
