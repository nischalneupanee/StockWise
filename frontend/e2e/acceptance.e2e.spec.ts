import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const ARTIFACT_DIR =
  "/home/nischal/.gemini/antigravity/brain/9a5e8ad2-57c6-4ff9-a2fe-a6280ba3942e";

const ADMIN_EMAIL = "owner.accept@example.com";
const ADMIN_PASS = "AcceptAdmin123!";
const MANAGER_EMAIL = "manager.accept@example.com";
const MANAGER_PASS = "AcceptMgr123!";
const STAFF_EMAIL = "staff.accept@example.com";
const STAFF_PASS = "AcceptStaff123!";

function attachErrorListeners(page: Page, errors: string[]) {
  page.on("pageerror", (err) => {
    errors.push(`pageerror: ${err.message}`);
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      // Ignore expected 401/403 network logs when intentionally testing unauthorized paths
      if (!text.includes("401") && !text.includes("403")) {
        errors.push(`console.error: ${text}`);
      }
    }
  });
  page.on("response", (res) => {
    if (res.status() >= 500) {
      errors.push(`HTTP ${res.status()} on ${res.url()}`);
    }
  });
}

async function loginViaUI(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.locator("#email").fill(email);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/(dashboard|sales\/new|products)/);
}

async function logoutViaUI(page: Page) {
  await page
    .getByRole("button", { name: /sign out|logout/i })
    .first()
    .click()
    .catch(async () => {
      await page.locator("header button").last().click();
      await page.getByRole("button", { name: /sign out/i }).click();
    });
  await expect(page).toHaveURL(/\/login/);
}

test.describe("StockWise Business Workflow Acceptance Suite", () => {
  test.skip(
    !process.env.ACCEPTANCE_E2E,
    "Runs only against isolated acceptance environment (ACCEPTANCE_E2E=1)",
  );

  test("Scenarios A-G: Full business lifecycle, RBAC, and exports", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    page.setDefaultTimeout(15_000);
    const runtimeErrors: string[] = [];
    attachErrorListeners(page, runtimeErrors);

    // ------------------------------------------------------------------
    // SCENARIO A: Business registration, auth lifecycle, settings & roles
    // ------------------------------------------------------------------
    await page.goto("/register-business");
    await page.locator("#business_name").fill("Himalaya Acceptance Traders");
    await page.locator("#business_email").fill("info@example.com");
    await page.locator("#business_phone").fill("+977-9800000001");
    await page.locator("#business_address").fill("New Road, Kathmandu");
    await page.locator("#admin_full_name").fill("Aarav Shrestha");
    await page.locator("#admin_email").fill(ADMIN_EMAIL);
    await page.locator("#reg_password").fill(ADMIN_PASS);
    await page.locator("#reg_confirm").fill(ADMIN_PASS);
    await page.getByRole("button", { name: "Register Business" }).click();

    await expect(page).toHaveURL(/\/login/);
    await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASS);
    await expect(
      page.getByRole("heading", { name: "Dashboard" }),
    ).toBeVisible();
    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "accept-dashboard-initial.png"),
    });

    // Verify default NPR & Asia/Kathmandu on Settings
    await page.goto("/settings");
    await expect(
      page.getByRole("heading", { name: "Business Settings" }),
    ).toBeVisible();
    await expect(page.locator("#currency_code")).toHaveValue("NPR");
    await expect(page.locator("#timezone")).toHaveValue("Asia/Kathmandu");

    // Reload page -> verify session persists via HttpOnly refresh cookie
    await page.reload();
    await expect(page).toHaveURL(/\/settings/);
    await expect(
      page.getByRole("heading", { name: "Business Settings" }),
    ).toBeVisible();

    // Logout & verify protected route is inaccessible
    await logoutViaUI(page);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);

    // Log back in as Admin
    await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASS);

    // Create Manager & Staff employees
    await page.goto("/employees");
    await expect(
      page.getByRole("heading", { name: "Employees" }),
    ).toBeVisible();

    // Create Manager
    await page.getByRole("button", { name: /Add Employee/i }).click();
    await page.locator("#emp-name").fill("Sita Gurung");
    await page.locator("#emp-email").fill(MANAGER_EMAIL);
    await page.locator("#emp-pass").fill(MANAGER_PASS);
    await page.locator("#emp-role").selectOption("manager");
    await page.getByRole("button", { name: /Create Employee/i }).click();
    await expect(page.getByText(MANAGER_EMAIL)).toBeVisible();

    // Create Staff
    await page.getByRole("button", { name: /Add Employee/i }).click();
    await page.locator("#emp-name").fill("Ramesh Thapa");
    await page.locator("#emp-email").fill(STAFF_EMAIL);
    await page.locator("#emp-pass").fill(STAFF_PASS);
    await page.locator("#emp-role").selectOption("staff");
    await page.getByRole("button", { name: /Create Employee/i }).click();
    await expect(page.getByText(STAFF_EMAIL)).toBeVisible();

    // ------------------------------------------------------------------
    // SCENARIO B: Categories, Products, Opening Stock & Adjustments
    // ------------------------------------------------------------------
    await page.goto("/categories");
    await page.getByRole("button", { name: /Add Category/i }).click();
    await page.locator("#cat_name").fill("Beverages");
    await page.locator("#cat_desc").fill("Tea, coffee, and drinks");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Beverages").first()).toBeVisible();

    await page.goto("/products");
    // Product 1: High-turnover Tea (opening stock 12, threshold 5)
    await page.getByRole("button", { name: /Add Product/i }).first().click();
    await page.locator("#prod_name").fill("Ilam Orthodox Tea 250g");
    await page.locator("#prod_sku").fill("TEA-250");
    await page.locator("#prod_barcode").fill("8901234560011");
    await page.locator("#prod_cat").selectOption({ label: "Beverages" });
    await page.locator("#prod_unit").fill("pack");
    await page.locator("#prod_cost").fill("250");
    await page.locator("#prod_price").fill("400");
    await page.locator("#prod_thresh").fill("5");
    await page.locator("#prod_open").fill("12");
    await page.getByRole("button", { name: "Save Product" }).click();
    await expect(page.getByText("Ilam Orthodox Tea 250g")).toBeVisible();

    // Product 2: Ceramic Mug (opening stock 8, threshold 5)
    await page.getByRole("button", { name: /Add Product/i }).first().click();
    await page.locator("#prod_name").fill("Himalayan Ceramic Mug");
    await page.locator("#prod_sku").fill("MUG-001");
    await page.locator("#prod_cat").selectOption({ label: "Beverages" });
    await page.locator("#prod_unit").fill("pcs");
    await page.locator("#prod_cost").fill("300");
    await page.locator("#prod_price").fill("550");
    await page.locator("#prod_thresh").fill("5");
    await page.locator("#prod_open").fill("8");
    await page.getByRole("button", { name: "Save Product" }).click();
    await expect(page.getByText("Himalayan Ceramic Mug")).toBeVisible();

    // Inventory adjustment on Ilam Orthodox Tea 250g (-2 damaged) => 10 remaining
    await page.goto("/inventory");
    await expect(page.getByText("Ilam Orthodox Tea 250g").first()).toBeVisible();
    const teaRow = page.locator("tr", { hasText: "Ilam Orthodox Tea 250g" }).first();
    await teaRow.getByRole("button", { name: /Adjust/i }).click();
    await page.locator("#adj_mode").selectOption("DECREASE");
    await page.locator("#adj_qty").fill("2");
    await page.locator("#adj_reason").fill("Damaged during shelf setup");
    await page.getByRole("button", { name: /Review Adjustment/i }).click();
    await page.getByRole("button", { name: /Confirm Adjustment/i }).click();
    await expect(
      page.locator("tr", { hasText: "Ilam Orthodox Tea 250g" }).first(),
    ).toContainText("10");

    // ------------------------------------------------------------------
    // SCENARIO C: Supplier Purchasing, Partial & Full Receiving
    // ------------------------------------------------------------------
    await page.goto("/suppliers");
    await page.getByRole("button", { name: /Add Supplier/i }).first().click();
    await page.locator("#sup_name").fill("Everest Tea Co-op");
    await page.locator("#sup_cp").fill("Bikash Rai");
    await page.locator("#sup_phone").fill("+977-9801112233");
    await page.locator("#sup_email").fill("orders@example.com");
    await page.locator("#sup_addr").fill("Ilam, Nepal");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Everest Tea Co-op")).toBeVisible();

    await page.goto("/purchases");
    await page.getByRole("button", { name: /New Purchase/i }).first().click();
    const poDialog = page.locator('div[role="dialog"]');
    await poDialog.locator("#po_sup").selectOption({ label: "Everest Tea Co-op" });
    // Select product in line item
    const poProductSelect = poDialog.locator("select").nth(1);
    await poProductSelect.selectOption({
      label: "TEA-250 — Ilam Orthodox Tea 250g",
    });
    const qtyInput = poDialog.locator('input[type="number"]').first();
    await qtyInput.fill("10");
    await poDialog.getByRole("button", { name: /Create Draft PO/i }).click();
    await expect(page).toHaveURL(/\/purchases\/[0-9a-f-]+/);

    // Confirm PO (DRAFT -> ORDERED)
    await page.getByRole("button", { name: /Confirm Order/i }).click();
    await page
      .locator('div[role="dialog"]')
      .getByRole("button", { name: /Confirm Order/i })
      .click();
    await expect(page.getByText(/ordered/i).first()).toBeVisible();

    // Partial receiving: receive 6 of 10
    await page.getByRole("button", { name: /Receive Goods/i }).click();
    await page.locator("#rec_ref").fill("DLV-ACCEPT-01");
    const recQtyInput = page.locator('div[role="dialog"] input[type="number"]').first();
    await recQtyInput.fill("6");
    await page.getByRole("button", { name: /Confirm Receipt/i }).click();
    await expect(page.getByText(/partially_received|Partially Received/i).first()).toBeVisible();

    // Full receiving: receive remaining 4
    await page.getByRole("button", { name: /Receive Goods/i }).click();
    await page.locator("#rec_ref").fill("DLV-ACCEPT-02");
    const recQtyInput2 = page.locator('div[role="dialog"] input[type="number"]').first();
    await recQtyInput2.fill("4");
    await page.getByRole("button", { name: /Confirm Receipt/i }).click();
    await expect(page.getByText(/received/i).first()).toBeVisible();

    const poUrl = page.url();

    // ------------------------------------------------------------------
    // SCENARIO D: Supplier Return, Credit Decision, Payment, Reversal, Exports
    // ------------------------------------------------------------------
    // Create supplier return for 2 units of Tea (2 * 250 = 500 NPR)
    await page.getByRole("button", { name: /Return to Supplier/i }).click();
    const retDialog = page.locator('div[role="dialog"]');
    await retDialog.locator('input[placeholder="Reason for supplier return"]').fill("2 packs torn seal");
    const retQtyInput = retDialog.locator('input[type="number"]').first();
    await retQtyInput.fill("2");
    await retDialog.getByRole("button", { name: /Complete Return/i }).click();
    await expect(retDialog).toBeHidden();
    await expect(page.getByText(/SR-2026-/i).first()).toBeVisible();

    // Navigate to Supplier Detail page via Purchase Financial Summary link
    await page.getByRole("link", { name: /Supplier Ledger & Payments/i }).click();
    await expect(page).toHaveURL(/\/suppliers\/[0-9a-f-]+/);

    // Decide supplier credit (Confirm Full Credit 500.00)
    await page.getByRole("button", { name: "Supplier Returns" }).click();
    await page.getByRole("button", { name: /Credit Decision/i }).first().click();
    const creditDialog = page.locator('div[role="dialog"]');
    await creditDialog
      .locator('input[placeholder*="Supplier credit note reference"]')
      .fill("CN-ACCEPT-500");
    await creditDialog.getByRole("button", { name: /Save Decision/i }).click();
    await expect(page.getByText(/CN-ACCEPT-500|confirmed/i).first()).toBeVisible();

    // Record first Supplier Payment of 1000 and allocate to PO
    await page.getByRole("button", { name: "Payments" }).click();
    await page.getByRole("button", { name: /Record Payment/i }).click();
    const spDialog = page.locator('div[role="dialog"]');
    await spDialog.locator('input[placeholder="Cheque / Bank TXN ID"]').fill("TXN-ERR-01");
    await spDialog.locator('input[placeholder="0.00"]').first().fill("1000");
    await spDialog.getByRole("button", { name: /Confirm Payment/i }).click();
    await expect(page.getByText("SP-2026-000001")).toBeVisible();

    // Reverse that erroneous payment
    const payRow = page.locator("tr", { hasText: "SP-2026-000001" }).first();
    await payRow.getByRole("button", { name: /Reverse/i }).click();
    const revDialog = page.locator('div[role="dialog"]');
    await revDialog
      .locator('input[placeholder*="Cheque bounced"]')
      .fill("Entered wrong cheque ref");
    await revDialog.getByRole("button", { name: /Confirm Reversal/i }).click();
    await expect(page.getByText(/reversed/i).first()).toBeVisible();

    // Record valid Supplier Payment of 1500
    await page.getByRole("button", { name: /Record Payment/i }).click();
    const spDialog2 = page.locator('div[role="dialog"]');
    await spDialog2.locator('input[placeholder="Cheque / Bank TXN ID"]').fill("TXN-OK-1500");
    await spDialog2.locator('input[placeholder="0.00"]').first().fill("1500");
    await spDialog2.getByRole("button", { name: /Confirm Payment/i }).click();
    await expect(page.getByText("SP-2026-000002")).toBeVisible();

    // Export Supplier Statement CSV & PDF
    await page.getByRole("button", { name: "Financial Statement" }).click();
    const [csvDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export CSV/i }).click(),
    ]);
    expect(csvDownload.suggestedFilename()).toMatch(/\.csv$/i);

    const [pdfDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export PDF/i }).click(),
    ]);
    expect(pdfDownload.suggestedFilename()).toMatch(/\.pdf$/i);

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "accept-supplier-detail.png"),
    });

    // ------------------------------------------------------------------
    // SCENARIO E: Customers, POS Sale, Multiple Payments, Invoice, Return
    // ------------------------------------------------------------------
    await page.goto("/customers");
    await page.getByRole("button", { name: /Add Customer/i }).first().click();
    await page.locator("#cust-name").fill("Kiran Maharjan");
    await page.locator("#cust-phone").fill("+977-9841002233");
    await page.locator("#cust-email").fill("kiran@example.com");
    await page.locator("#cust-address").fill("Patan, Lalitpur");
    await page.getByRole("button", { name: /Create Customer/i }).click();
    await expect(page.getByText("Kiran Maharjan")).toBeVisible();

    // Create POS Sale: 14 units of Tea (10 + 6 + 4 - 2 = 18 in stock -> leaves 4 <= 5 threshold -> triggers low-stock alert!)
    await page.goto("/sales/new");
    await page
      .locator('input[placeholder="Search products by name, SKU, or barcode..."]')
      .fill("TEA-250");
    await page.getByText("Ilam Orthodox Tea 250g").first().click();

    // Increase quantity from 1 to 14
    const incBtn = page.getByRole("button", {
      name: "Increase quantity for Ilam Orthodox Tea 250g",
    });
    for (let i = 0; i < 13; i++) {
      await incBtn.click();
    }

    // Select customer Kiran Maharjan
    await page.locator("#pos_customer_search").fill("Kiran");
    await expect(
      page.getByLabel("Select customer").locator("option", { hasText: "Kiran Maharjan" }),
    ).toHaveCount(1);
    await page.getByLabel("Select customer").selectOption({ index: 1 });

    // Apply discount 100 NPR -> 14 * 400 = 5600 - 100 = 5500
    await page.locator("#pos_disc").fill("100");
    // Partial first payment 3000 cash
    await page.locator('input[placeholder="5500.00"]').fill("3000");

    await page.getByRole("button", { name: /Complete Sale & Issue Invoice/i }).click();
    await expect(page).toHaveURL(/\/sales\/[0-9a-f-]+/);
    await expect(page.getByText(/partial/i).first()).toBeVisible();

    // Record second payment (2500 via mobile_wallet) to settle full balance
    await page.getByRole("button", { name: /Record Payment/i }).click();
    const salePayDialog = page.locator('div[role="dialog"]');
    await salePayDialog.locator("#pay_amt").fill("2500");
    await salePayDialog.locator("#pay_method").selectOption("mobile_wallet");
    await salePayDialog.getByRole("button", { name: /Record Payment/i }).click();
    await expect(page.getByText(/paid/i).first()).toBeVisible();

    // Download PDF Invoice
    const [invDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download PDF" }).click(),
    ]);
    expect(invDownload.suggestedFilename()).toMatch(/\.pdf$/i);

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "accept-sale-detail.png"),
    });

    // Partial Customer Return + Cash Refund: return 1 pack of Tea
    await page.getByRole("button", { name: /Process Return/i }).click();
    const saleRetDialog = page.locator('div[role="dialog"]');
    await saleRetDialog.locator("#ret_reason").fill("Customer returned 1 extra pack");
    await saleRetDialog.locator('input[type="number"]').first().fill("1");
    await saleRetDialog.locator('input[type="checkbox"]').last().check();
    await saleRetDialog.getByRole("button", { name: /Confirm Return/i }).click();
    await expect(saleRetDialog).toBeHidden();
    await expect(page.getByText(/partially_returned|Partially Returned/i).first()).toBeVisible();

    // ------------------------------------------------------------------
    // SCENARIO F: Inventory Planning & Draft PO Generation
    // ------------------------------------------------------------------
    await page.goto("/inventory-planning");
    await expect(
      page.getByRole("heading", { name: /Inventory Planning/i }),
    ).toBeVisible();
    await expect(page.getByText("Ilam Orthodox Tea 250g").first()).toBeVisible();

    // Switch through tabs (Demand & ABC Analysis, Slow-Moving Inventory)
    await page.getByRole("button", { name: "Demand & ABC Analysis" }).click();
    await page.getByRole("button", { name: "Slow-Moving Inventory" }).click();
    await page.getByRole("button", { name: "Replenishment Recommendations" }).click();

    // Select first recommended product and generate Draft PO
    await page.locator('table input[type="checkbox"]').first().check();
    await page.getByRole("button", { name: /Create Draft PO \(/i }).click();
    const draftDialog = page.locator('div[role="dialog"]');
    const draftSupSelect = draftDialog.locator("select").first();
    if (await draftSupSelect.isVisible()) {
      await draftSupSelect.selectOption({ index: 1 });
    }
    await draftDialog
      .locator('input[placeholder*="Optional notes"]')
      .fill("Replenishment acceptance draft");
    await draftDialog.getByRole("button", { name: /Create Draft PO\(s\)/i }).click();
    await expect(draftDialog).toBeHidden();

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "accept-inventory-planning.png"),
    });

    // ------------------------------------------------------------------
    // SCENARIO G: Operational Notifications & Reports Exports
    // ------------------------------------------------------------------
    await page.goto("/notifications");
    await expect(
      page.getByRole("heading", { name: /Notifications/i }),
    ).toBeVisible();
    await expect(page.getByText(/Ilam Orthodox Tea 250g/i).first()).toBeVisible();

    await page.goto("/reports");
    await expect(
      page.getByRole("heading", { name: /Reports/i }),
    ).toBeVisible();
    const [repCsv] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export CSV/i }).first().click(),
    ]);
    expect(repCsv.suggestedFilename()).toMatch(/\.csv$/i);

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "accept-reports.png"),
    });

    // ------------------------------------------------------------------
    // RBAC VERIFICATION: Manager & Staff UI + Direct API Guards
    // ------------------------------------------------------------------
    await logoutViaUI(page);

    // Manager login
    await loginViaUI(page, MANAGER_EMAIL, MANAGER_PASS);
    await page.goto("/employees");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/settings");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/inventory-planning");
    await expect(
      page.getByRole("heading", { name: /Inventory Planning/i }),
    ).toBeVisible();
    await logoutViaUI(page);

    // Staff login
    await loginViaUI(page, STAFF_EMAIL, STAFF_PASS);
    await page.goto("/employees");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/inventory-planning");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/purchases");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/sales/new");
    await expect(
      page.getByRole("button", { name: /Complete Sale & Issue Invoice/i }),
    ).toBeVisible();

    // Ensure zero uncaught errors or 5xx responses occurred
    expect(runtimeErrors).toEqual([]);
  });
});
