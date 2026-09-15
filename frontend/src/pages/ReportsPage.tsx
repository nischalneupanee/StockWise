import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Download,
  FileSpreadsheet,
  FileText,
  BarChart3,
  Package,
  ShoppingCart,
  TrendingUp,
  Users,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  BarChart,
  Bar,
} from "recharts";
import { reportsApi, type ReportDateParams } from "@/api/reports";
import type { DatePreset } from "@/types";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatCard } from "@/components/shared/StatCard";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { ErrorState } from "@/components/shared/ErrorState";
import { EmptyState } from "@/components/shared/EmptyState";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { extractErrorMessage } from "@/api/client";
import { formatCurrency } from "@/utils/format";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";

type ReportTab = "sales" | "inventory" | "purchases" | "products" | "customers";

const TABS: Array<{ id: ReportTab; label: string; icon: typeof BarChart3 }> = [
  { id: "sales", label: "Sales", icon: TrendingUp },
  { id: "inventory", label: "Inventory", icon: Package },
  { id: "purchases", label: "Purchases", icon: ShoppingCart },
  { id: "products", label: "Products", icon: BarChart3 },
  { id: "customers", label: "Customers", icon: Users },
];

export function ReportsPage() {
  const { showSuccess, showError } = useToast();
  const { currencyCode, currencySymbol } = useBusinessSettings();

  const [tab, setTab] = useState<ReportTab>("sales");
  const [preset, setPreset] = useState<DatePreset>("last_30_days");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [groupBy, setGroupBy] = useState<"day" | "week" | "month">("day");
  const [exporting, setExporting] = useState<"csv" | "pdf" | null>(null);

  const queryParams: ReportDateParams =
    preset === "custom"
      ? {
          preset: "custom",
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          group_by: groupBy,
        }
      : { preset, group_by: groupBy };

  const customReady = preset !== "custom" || (Boolean(startDate) && Boolean(endDate));

  const salesQuery = useQuery({
    queryKey: ["reports", "sales", queryParams],
    queryFn: () => reportsApi.sales(queryParams),
    enabled: tab === "sales" && customReady,
  });

  const inventoryQuery = useQuery({
    queryKey: ["reports", "inventory", queryParams],
    queryFn: () => reportsApi.inventory(queryParams),
    enabled: tab === "inventory" && customReady,
  });

  const purchasesQuery = useQuery({
    queryKey: ["reports", "purchases", queryParams],
    queryFn: () => reportsApi.purchases(queryParams),
    enabled: tab === "purchases" && customReady,
  });

  const productsQuery = useQuery({
    queryKey: ["reports", "products", queryParams],
    queryFn: () => reportsApi.products(queryParams),
    enabled: tab === "products" && customReady,
  });

  const customersQuery = useQuery({
    queryKey: ["reports", "customers", queryParams],
    queryFn: () => reportsApi.customers(queryParams),
    enabled: tab === "customers" && customReady,
  });

  const handleExport = async (format: "csv" | "pdf") => {
    if (!customReady) {
      showError("Please provide both start and end dates for custom range export.");
      return;
    }
    setExporting(format);
    try {
      const blob = await reportsApi.exportReport(tab, format, queryParams);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `stockwise-${tab}-report.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showSuccess(`${tab.toUpperCase()} report exported as ${format.toUpperCase()}.`);
    } catch (err) {
      showError(extractErrorMessage(err));
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports & Analytics"
        description="Operational and financial reports powered by live transaction records."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={exporting !== null}
              onClick={() => handleExport("csv")}
            >
              <FileSpreadsheet className="mr-1.5 h-4 w-4" />
              {exporting === "csv" ? "Exporting..." : "Export CSV"}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={exporting !== null}
              onClick={() => handleExport("pdf")}
            >
              <FileText className="mr-1.5 h-4 w-4" />
              {exporting === "pdf" ? "Exporting..." : "Export PDF"}
            </Button>
          </div>
        }
      />

      <div className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-1.5">
          {TABS.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={preset}
            onChange={(e) => setPreset(e.target.value as DatePreset)}
            className="w-40"
            aria-label="Date preset"
          >
            <option value="today">Today</option>
            <option value="yesterday">Yesterday</option>
            <option value="last_7_days">Last 7 days</option>
            <option value="last_30_days">Last 30 days</option>
            <option value="this_month">This month</option>
            <option value="previous_month">Previous month</option>
            <option value="this_year">This year</option>
            <option value="custom">Custom range</option>
          </Select>

          {preset === "custom" && (
            <>
              <Input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="w-36"
                aria-label="Start date"
              />
              <Input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="w-36"
                aria-label="End date"
              />
            </>
          )}

          {tab === "sales" && (
            <Select
              value={groupBy}
              onChange={(e) =>
                setGroupBy(e.target.value as "day" | "week" | "month")
              }
              className="w-28"
              aria-label="Group by"
            >
              <option value="day">Daily</option>
              <option value="week">Weekly</option>
              <option value="month">Monthly</option>
            </Select>
          )}
        </div>
      </div>

      {!customReady && (
        <Card>
          <CardContent className="flex items-center gap-2 p-6 text-sm text-slate-600">
            <Download className="h-4 w-4 text-slate-400" />
            Select both start and end dates to load the custom range report.
          </CardContent>
        </Card>
      )}

      {tab === "sales" && customReady && (
        <SalesReportSection
          query={salesQuery}
          currencyCode={currencyCode}
          currencySymbol={currencySymbol}
        />
      )}

      {tab === "inventory" && customReady && (
        <InventoryReportSection query={inventoryQuery} />
      )}

      {tab === "purchases" && customReady && (
        <PurchasesReportSection
          query={purchasesQuery}
          currencyCode={currencyCode}
          currencySymbol={currencySymbol}
        />
      )}

      {tab === "products" && customReady && (
        <ProductsReportSection query={productsQuery} />
      )}

      {tab === "customers" && customReady && (
        <CustomersReportSection query={customersQuery} />
      )}
    </div>
  );
}

function SalesReportSection({
  query,
  currencyCode,
  currencySymbol,
}: {
  query: ReturnType<typeof useQuery<Awaited<ReturnType<typeof reportsApi.sales>>>>;
  currencyCode: string;
  currencySymbol: string;
}) {
  if (query.isLoading) return <TableSkeleton rows={5} />;
  if (query.isError)
    return (
      <ErrorState
        title="Failed to load sales report"
        message={extractErrorMessage(query.error)}
        onRetry={() => query.refetch()}
      />
    );
  const data = query.data;
  if (!data) return null;

  const chartData = data.time_series.map((p) => ({
    date: p.bucket_date,
    sales: Number(p.gross_sales),
    transactions: p.transactions_count,
  }));

  const topCols: Column<(typeof data.top_products_by_revenue)[number]>[] = [
    { header: "SKU", accessor: (r) => <span className="font-mono text-xs">{r.sku}</span> },
    { header: "Product", accessor: (r) => <span className="font-medium">{r.product_name}</span> },
    { header: "Qty Sold", accessor: (r) => <span className="tabular-nums">{r.quantity_sold}</span> },
    { header: "Revenue", accessor: (r) => <CurrencyDisplay amount={r.revenue} className="font-medium" /> },
  ];

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Gross Sales"
          value={formatCurrency(data.gross_sales, currencyCode, currencySymbol)}
          subtitle={`${data.transactions_count} completed orders`}
        />
        <StatCard
          title="Net Sales"
          value={formatCurrency(data.net_sales, currencyCode, currencySymbol)}
          subtitle={`Returns: ${formatCurrency(data.accepted_returns, currencyCode, currencySymbol)}`}
        />
        <StatCard
          title="Payments Collected"
          value={formatCurrency(data.payments_collected, currencyCode, currencySymbol)}
          subtitle={`Refunds: ${formatCurrency(data.refunds_recorded, currencyCode, currencySymbol)}`}
        />
        <StatCard
          title="Outstanding Receivables"
          value={formatCurrency(data.outstanding_receivables, currencyCode, currencySymbol)}
          subtitle={`AOV: ${formatCurrency(data.average_order_value, currencyCode, currencySymbol)}`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">Sales Trend</CardTitle>
          </CardHeader>
          <CardContent className="h-72">
            {chartData.length === 0 ? (
              <div className="flex h-full items-center justify-center text-sm text-slate-500">
                No sales transactions in this period.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} />
                  <Tooltip
                    formatter={(val: number) =>
                      formatCurrency(val, currencyCode, currencySymbol)
                    }
                  />
                  <Area
                    type="monotone"
                    dataKey="sales"
                    stroke="#0f172a"
                    fill="#cbd5e1"
                    strokeWidth={2}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">By Payment Method</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.by_payment_method.length === 0 ? (
              <p className="text-sm text-slate-500">No payments recorded.</p>
            ) : (
              data.by_payment_method.map((pm) => (
                <div
                  key={pm.payment_method}
                  className="flex items-center justify-between border-b border-slate-100 pb-2 text-sm last:border-0"
                >
                  <div>
                    <p className="font-medium capitalize text-slate-900">
                      {pm.payment_method.replace(/_/g, " ").toLowerCase()}
                    </p>
                    <p className="text-xs text-slate-500">
                      {pm.transactions_count} payments
                    </p>
                  </div>
                  <CurrencyDisplay
                    amount={pm.amount_collected}
                    className="font-medium"
                  />
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Top Products by Revenue</CardTitle>
        </CardHeader>
        <CardContent>
          {data.top_products_by_revenue.length === 0 ? (
            <EmptyState
              title="No product sales in this period"
              description="Completed sales in this range will populate top-selling products."
            />
          ) : (
            <DataTable
              columns={topCols}
              data={data.top_products_by_revenue}
              keyExtractor={(r) => r.product_id}
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function InventoryReportSection({
  query,
}: {
  query: ReturnType<
    typeof useQuery<Awaited<ReturnType<typeof reportsApi.inventory>>>
  >;
}) {
  const { currencyCode, currencySymbol } = useBusinessSettings();
  if (query.isLoading) return <TableSkeleton rows={5} />;
  if (query.isError)
    return (
      <ErrorState
        title="Failed to load inventory report"
        message={extractErrorMessage(query.error)}
        onRetry={() => query.refetch()}
      />
    );
  const data = query.data;
  if (!data) return null;

  const catCols: Column<(typeof data.by_category)[number]>[] = [
    { header: "Category", accessor: (r) => <span className="font-medium">{r.category_name}</span> },
    { header: "Products", accessor: (r) => <span className="tabular-nums">{r.product_count}</span> },
    { header: "Units", accessor: (r) => <span className="tabular-nums">{r.total_units}</span> },
    { header: "Cost Valuation", accessor: (r) => <CurrencyDisplay amount={r.valuation_cost} className="font-medium" /> },
    { header: "Retail Value", accessor: (r) => <CurrencyDisplay amount={r.estimated_retail_value} /> },
  ];

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Total Stock Units"
          value={String(data.summary.total_units_in_stock)}
          subtitle={`${data.summary.total_active_products} active products`}
        />
        <StatCard
          title="Cost Valuation"
          value={formatCurrency(data.summary.inventory_valuation_cost, currencyCode, currencySymbol)}
          subtitle={`${data.zero_cost_stocked_products_count} zero-cost stocked items`}
        />
        <StatCard
          title="Low Stock / Out of Stock"
          value={`${data.summary.low_stock_count} / ${data.summary.out_of_stock_count}`}
          subtitle={`${data.archived_products_count} archived products`}
        />
        <StatCard
          title="Period Movements"
          value={`+${data.movement_summary.received_units} / -${data.movement_summary.sold_units}`}
          subtitle={`Returned: ${data.movement_summary.returned_units}`}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Valuation by Category</CardTitle>
        </CardHeader>
        <CardContent>
          {data.by_category.length === 0 ? (
            <EmptyState
              title="No inventory categories found"
              description="Assign categories to products to see category-level valuation."
            />
          ) : (
            <DataTable
              columns={catCols}
              data={data.by_category}
              keyExtractor={(r) => r.category_id ?? r.category_name}
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function PurchasesReportSection({
  query,
  currencyCode,
  currencySymbol,
}: {
  query: ReturnType<
    typeof useQuery<Awaited<ReturnType<typeof reportsApi.purchases>>>
  >;
  currencyCode: string;
  currencySymbol: string;
}) {
  if (query.isLoading) return <TableSkeleton rows={5} />;
  if (query.isError)
    return (
      <ErrorState
        title="Failed to load purchases report"
        message={extractErrorMessage(query.error)}
        onRetry={() => query.refetch()}
      />
    );
  const data = query.data;
  if (!data) return null;

  const supplierCols: Column<(typeof data.by_supplier)[number]>[] = [
    { header: "Supplier", accessor: (r) => <span className="font-medium">{r.supplier_name}</span> },
    { header: "Orders", accessor: (r) => <span className="tabular-nums">{r.purchase_count}</span> },
    { header: "Ordered", accessor: (r) => <CurrencyDisplay amount={r.ordered_value} /> },
    { header: "Received", accessor: (r) => <CurrencyDisplay amount={r.received_value} className="font-medium" /> },
  ];

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Purchase Orders"
          value={String(data.purchase_count)}
          subtitle={`${data.partially_received_count} partially received`}
        />
        <StatCard
          title="Ordered Value"
          value={formatCurrency(data.ordered_value, currencyCode, currencySymbol)}
        />
        <StatCard
          title="Received Value"
          value={formatCurrency(data.received_value, currencyCode, currencySymbol)}
        />
        <StatCard
          title="Outstanding Value"
          value={formatCurrency(data.outstanding_value, currencyCode, currencySymbol)}
          subtitle={`${data.cancelled_count} cancelled`}
        />
      </div>

      {data.trends.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Purchase Order Trend</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.trends.map((t) => ({
                  date: t.order_date,
                  value: Number(t.ordered_value),
                }))}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip
                  formatter={(val: number) =>
                    formatCurrency(val, currencyCode, currencySymbol)
                  }
                />
                <Bar dataKey="value" fill="#0f172a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Purchases by Supplier</CardTitle>
        </CardHeader>
        <CardContent>
          {data.by_supplier.length === 0 ? (
            <EmptyState
              title="No purchases in this period"
              description="Supplier purchase orders in this date range will appear here."
            />
          ) : (
            <DataTable
              columns={supplierCols}
              data={data.by_supplier}
              keyExtractor={(r) => r.supplier_id}
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function ProductsReportSection({
  query,
}: {
  query: ReturnType<
    typeof useQuery<Awaited<ReturnType<typeof reportsApi.products>>>
  >;
}) {
  if (query.isLoading) return <TableSkeleton rows={5} />;
  if (query.isError)
    return (
      <ErrorState
        title="Failed to load products report"
        message={extractErrorMessage(query.error)}
        onRetry={() => query.refetch()}
      />
    );
  const data = query.data;
  if (!data) return null;

  const cols: Column<(typeof data.best_selling)[number]>[] = [
    { header: "SKU", accessor: (r) => <span className="font-mono text-xs">{r.sku}</span> },
    { header: "Product", accessor: (r) => <span className="font-medium">{r.name}</span> },
    { header: "Category", accessor: (r) => r.category_name ?? "—" },
    { header: "Stock", accessor: (r) => <span className="tabular-nums">{r.current_stock}</span> },
    { header: "Qty Sold", accessor: (r) => <span className="tabular-nums">{r.quantity_sold}</span> },
    { header: "Revenue", accessor: (r) => <CurrencyDisplay amount={r.revenue} className="font-medium" /> },
  ];

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Best-Selling Products</CardTitle>
        </CardHeader>
        <CardContent>
          {data.best_selling.length === 0 ? (
            <EmptyState
              title="No sales recorded in this period"
              description="Best-selling products will appear once sales are completed."
            />
          ) : (
            <DataTable
              columns={cols}
              data={data.best_selling}
              keyExtractor={(r) => r.product_id}
            />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">No Sales in Selected Period</CardTitle>
        </CardHeader>
        <CardContent>
          {data.no_sales_in_period.length === 0 ? (
            <EmptyState
              title="All active products had sales in this period"
              description="No slow-moving or zero-sale products found for this range."
            />
          ) : (
            <DataTable
              columns={cols}
              data={data.no_sales_in_period}
              keyExtractor={(r) => r.product_id}
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function CustomersReportSection({
  query,
}: {
  query: ReturnType<
    typeof useQuery<Awaited<ReturnType<typeof reportsApi.customers>>>
  >;
}) {
  if (query.isLoading) return <TableSkeleton rows={4} />;
  if (query.isError)
    return (
      <ErrorState
        title="Failed to load customers report"
        message={extractErrorMessage(query.error)}
        onRetry={() => query.refetch()}
      />
    );
  const data = query.data;
  if (!data) return null;

  const cols: Column<(typeof data.top_customers)[number]>[] = [
    { header: "Customer", accessor: (r) => <span className="font-medium">{r.customer_name}</span> },
    { header: "Orders", accessor: (r) => <span className="tabular-nums">{r.orders_count}</span> },
    { header: "Gross Sales", accessor: (r) => <CurrencyDisplay amount={r.gross_sales} className="font-medium" /> },
    { header: "Avg. Order Value", accessor: (r) => <CurrencyDisplay amount={r.average_order_value} /> },
    { header: "Outstanding", accessor: (r) => <CurrencyDisplay amount={r.outstanding_balance} /> },
  ];

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard title="Active Customers" value={String(data.total_active_customers)} />
        <StatCard title="New Customers" value={String(data.new_customers)} />
        <StatCard title="Returning Customers" value={String(data.returning_customers)} />
      </div>

      {data.top_customers.length === 0 ? (
        <EmptyState
          title="No customer sales in this period"
          description="Completed customer and walk-in orders will appear here."
        />
      ) : (
        <DataTable
          columns={cols}
          data={data.top_customers}
          keyExtractor={(r) => r.customer_id ?? r.customer_name}
        />
      )}
    </div>
  );
}
