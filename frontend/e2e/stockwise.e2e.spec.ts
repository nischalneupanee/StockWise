import { expect, test, type Page } from "@playwright/test";

const ARTIFACT_DIR =
  "/home/nischal/.gemini/antigravity/brain/9a5e8ad2-57c6-4ff9-a2fe-a6280ba3942e";

const ADMIN_EMAIL = "admin@example.com";
const MANAGER_EMAIL = "manager1@example.com";
const STAFF_EMAIL = "staff1@example.com";
const DEV_PASSWORD = "DevAdminPassword123!";

async function loginViaUi(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function logoutViaUi(page: Page) {
  // Open user menu in header and click Sign out
  await page.getByRole("button", { name: /sign out|logout/i }).first().click().catch(async () => {
    const profileBtn = page.locator("header button").last();
    await profileBtn.click();
    await page.getByRole("button", { name: /sign out/i }).click();
  });
  await expect(page).toHaveURL(/\/login/);
}

test.describe("StockWise Real Browser End-to-End Verification", () => {
  test("Admin full-application walkthrough, session refresh, exports, and screenshots", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error" && !msg.text().includes("401 (Unauthorized)")) {
        consoleErrors.push(msg.text());
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    // 1. Unauthenticated redirect
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);

    // 2. Admin login + Dashboard + Reload (silent refresh cookie)
    await loginViaUi(page, ADMIN_EMAIL, DEV_PASSWORD);
    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
    await expect(page.getByText("Net Sales").first()).toBeVisible();
    await page.screenshot({ path: `${ARTIFACT_DIR}/e2e-dashboard.png`, fullPage: false });

    // 3. Products, Categories, Inventory, Purchases
    await page.goto("/products");
    await expect(page.getByRole("heading", { name: "Products" })).toBeVisible();
    await page.goto("/categories");
    await expect(page.getByRole("heading", { name: "Categories" })).toBeVisible();
    await page.goto("/inventory");
    await expect(page.getByRole("heading", { name: "Inventory" })).toBeVisible();
    await page.goto("/purchases");
    await expect(page.getByRole("heading", { name: "Purchases" })).toBeVisible();

    // 4. Suppliers -> Supplier Detail -> Financial Statement -> CSV & PDF Downloads
    await page.goto("/suppliers");
    await expect(page.getByRole("heading", { name: "Suppliers" })).toBeVisible();
    await expect(page.getByText("Outstanding Payable")).toBeVisible();

    await page
      .getByRole("button", { name: /View financials for Himalayan Tech Distributors/i })
      .click();
    await expect(page).toHaveURL(/\/suppliers\/.+/);
    await expect(page.getByText("Received Purchase Value")).toBeVisible();

    await page.getByRole("button", { name: "Financial Statement" }).click();
    await expect(page.getByText("Opening:")).toBeVisible();
    await page.screenshot({ path: `${ARTIFACT_DIR}/e2e-supplier-detail.png`, fullPage: false });

    const [csvDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export CSV/i }).click(),
    ]);
    expect(csvDownload.suggestedFilename()).toMatch(/supplier-statement-.*\.csv$/);

    const [pdfDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export PDF/i }).click(),
    ]);
    expect(pdfDownload.suggestedFilename()).toMatch(/supplier-statement-.*\.pdf$/);

    // 5. Sales, Customers, Reports
    await page.goto("/sales");
    await expect(page.getByRole("heading", { name: "Sales" })).toBeVisible();
    await page.goto("/customers");
    await expect(page.getByRole("heading", { name: "Customers" })).toBeVisible();
    await page.goto("/reports");
    await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();

    // 6. Inventory Planning -> Explain modal -> Analytics & Slow-Moving tabs
    await page.goto("/inventory-planning");
    await expect(page.getByRole("heading", { name: "Inventory Planning" })).toBeVisible();
    await expect(page.getByText("Products Analyzed")).toBeVisible();
    await page.locator('button[aria-label^="Explain "]').first().click();
    await expect(page.getByText(/Replenishment Explanation/)).toBeVisible();
    await page.keyboard.press("Escape");

    await page.getByRole("button", { name: "Demand & ABC Analysis" }).click();
    await expect(page.getByText("ABC Inventory Classification")).toBeVisible();
    await page.screenshot({
      path: `${ARTIFACT_DIR}/e2e-inventory-planning.png`,
      fullPage: false,
    });

    // 7. Notifications page + Bell
    await expect(page.getByRole("button", { name: /Notifications/i })).toBeVisible();
    await page.goto("/notifications");
    await expect(page.getByRole("heading", { name: "Notifications" })).toBeVisible();
    await page.screenshot({ path: `${ARTIFACT_DIR}/e2e-notifications.png`, fullPage: false });

    // 8. Logout & verify protected route blocks
    await logoutViaUi(page);
    await page.goto("/inventory-planning");
    await expect(page).toHaveURL(/\/login/);

    expect(serverErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("Manager and Staff RBAC navigation and route guards", async ({ page }) => {
    // Manager: sees Planning, Suppliers, Reports, Notifications; does NOT see Employees or Settings
    await loginViaUi(page, MANAGER_EMAIL, DEV_PASSWORD);
    await expect(page.getByRole("link", { name: "Planning" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Suppliers" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Reports" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Employees" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Settings" })).toHaveCount(0);
    await page.goto("/employees");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await logoutViaUi(page);

    // Staff: sees Sales & POS, Customers, Products; does NOT see Planning, Suppliers, Reports, or Bell
    await loginViaUi(page, STAFF_EMAIL, DEV_PASSWORD);
    await expect(page.getByRole("link", { name: "Sales & POS" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Customers" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Planning" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Suppliers" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Reports" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Notifications/i })).toHaveCount(0);

    await page.goto("/inventory-planning");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
    await page.goto("/reports");
    await expect(page.getByText(/Access Denied/i)).toBeVisible();
  });
});
