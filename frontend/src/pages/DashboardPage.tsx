import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Banknote,
  Boxes,
  ClipboardList,
  Package,
  ShoppingBag,
  TrendingUp,
  Users,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { extractErrorMessage } from "@/api/client";
import { dashboardApi } from "@/api/dashboard";
import { reportsApi } from "@/api/reports";
import { ErrorState } from "@/components/shared/ErrorState";
import { Skeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatCard } from "@/components/shared/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import type { DatePreset } from "@/types";
import { formatCurrency } from "@/utils/format";

export function DashboardPage() {
  const { can } = useAuth();
  const { currencyCode, currencySymbol } = useBusinessSettings();
  const [preset, setPreset] = useState<DatePreset>("last_30_days");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const customReady = preset !== "custom" || (Boolean(startDate) && Boolean(endDate));
  const queryParams =
    preset === "custom"
      ? { preset, start_date: startDate, end_date: endDate }
      : { preset };

  const overviewQuery = useQuery({
    queryKey: ["dashboard", "overview", queryParams],
    queryFn: () => dashboardApi.overview(queryParams),
    enabled: customReady,
  });

  const canReadReports = can("reports:read");
  const salesReportQuery = useQuery({
    queryKey: ["reports", "sales", queryParams],
    queryFn: () => reportsApi.sales({ ...queryParams, group_by: "day" }),
    enabled: customReady && canReadReports,
  });

  const fmt = (val: string | number) =>
    formatCurrency(val, currencyCode, currencySymbol);

  const data = overviewQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description={
          data
            ? `Showing metrics from ${data.period.start_date} to ${data.period.end_date} (${data.period.timezone})`
            : "Real-time operational overview"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Date range preset"
              value={preset}
              onChange={(e) => setPreset(e.target.value as DatePreset)}
              className="w-44"
            >
              <option value="today">Today</option>
              <option value="yesterday">Yesterday</option>
              <option value="last_7_days">Last 7 Days</option>
              <option value="last_30_days">Last 30 Days</option>
              <option value="this_month">This Month</option>
              <option value="previous_month">Previous Month</option>
              <option value="this_year">This Year</option>
              <option value="custom">Custom Range</option>
            </Select>
            {preset === "custom" && (
              <>
                <Input
                  type="date"
                  aria-label="Start date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="w-36"
                />
                <Input
                  type="date"
                  aria-label="End date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="w-36"
                />
              </>
            )}
          </div>
        }
      />

      {overviewQuery.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-28 w-full" />
          ))}
        </div>
      ) : overviewQuery.isError ? (
        <ErrorState
          message={extractErrorMessage(overviewQuery.error)}
          onRetry={() => overviewQuery.refetch()}
        />
      ) : data ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              title="Net Sales"
              value={fmt(data.sales.net_sales)}
              trendPct={data.sales.net_sales_change_pct}
              subtitle={`vs ${fmt(data.sales.prev_net_sales)} prev`}
              icon={TrendingUp}
            />
            <StatCard
              title="Completed Sales"
              value={data.sales.completed_sales_count}
              subtitle={`Avg order: ${fmt(data.sales.average_order_value)}`}
              icon={ShoppingBag}
            />
            <StatCard
              title="Payments Collected"
              value={fmt(data.financial.payments_collected)}
              subtitle={`Receivables: ${fmt(data.financial.outstanding_receivables)}`}
              icon={Banknote}
            />
            <StatCard
              title="Inventory Valuation"
              value={
                can("inventory:valuation:read")
                  ? fmt(data.inventory.inventory_valuation_cost)
                  : `${data.inventory.total_units_in_stock} units`
              }
              subtitle={`${data.inventory.total_active_products} active products`}
              icon={Boxes}
            />
            <StatCard
              title="Low Stock Products"
              value={data.inventory.low_stock_count}
              subtitle={`${data.inventory.out_of_stock_count} out of stock`}
              icon={AlertTriangle}
            />
            <StatCard
              title="Outstanding Purchases"
              value={fmt(data.purchasing.outstanding_value)}
              subtitle={`${data.purchasing.partially_received_count} partially received`}
              icon={ClipboardList}
            />
            <StatCard
              title="Active Customers"
              value={data.customers.total_active_customers}
              subtitle={`${data.customers.returning_customers} returning`}
              icon={Users}
            />
            <StatCard
              title="Units In Stock"
              value={data.inventory.total_units_in_stock}
              subtitle={`Gross sales: ${fmt(data.sales.gross_sales)}`}
              icon={Package}
            />
          </div>

          {canReadReports && salesReportQuery.data && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Sales Trend</CardTitle>
                </CardHeader>
                <CardContent className="h-72">
                  {salesReportQuery.data.time_series.length === 0 ? (
                    <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                      No completed sales in the selected period.
                    </div>
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={salesReportQuery.data.time_series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="bucket_date" tick={{ fontSize: 12 }} />
                        <YAxis tick={{ fontSize: 12 }} />
                        <Tooltip />
                        <Area
                          type="monotone"
                          dataKey="gross_sales"
                          name="Gross Sales"
                          stroke="#2563eb"
                          fill="#dbeafe"
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Payments by Method</CardTitle>
                </CardHeader>
                <CardContent className="h-72">
                  {salesReportQuery.data.by_payment_method.length === 0 ? (
                    <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                      No payments collected in the selected period.
                    </div>
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={salesReportQuery.data.by_payment_method}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="payment_method" tick={{ fontSize: 12 }} />
                        <YAxis tick={{ fontSize: 12 }} />
                        <Tooltip />
                        <Bar
                          dataKey="amount_collected"
                          name="Collected"
                          fill="#0f172a"
                          radius={[4, 4, 0, 0]}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
