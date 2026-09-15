import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Users, UserPlus, Repeat, Info } from "lucide-react";
import { reportsApi } from "@/api/reports";
import type { DatePreset } from "@/types";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatCard } from "@/components/shared/StatCard";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { ErrorState } from "@/components/shared/ErrorState";
import { EmptyState } from "@/components/shared/EmptyState";
import { Select } from "@/components/ui/select";
import { Card, CardContent } from "@/components/ui/card";
import { extractErrorMessage } from "@/api/client";

export function CustomersPage() {
  const [preset, setPreset] = useState<DatePreset>("last_30_days");

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["reports", "customers", preset],
    queryFn: () => reportsApi.customers({ preset }),
  });

  type TopCustomer = NonNullable<typeof data>["top_customers"][number];

  const columns: Column<TopCustomer>[] = [
    {
      header: "Customer",
      accessor: (row) => (
        <span className="font-medium text-slate-900">{row.customer_name}</span>
      ),
    },
    {
      header: "Orders",
      accessor: (row) => <span className="tabular-nums">{row.orders_count}</span>,
    },
    {
      header: "Gross Sales",
      accessor: (row) => (
        <CurrencyDisplay amount={row.gross_sales} className="font-medium" />
      ),
    },
    {
      header: "Avg. Order Value",
      accessor: (row) => <CurrencyDisplay amount={row.average_order_value} />,
    },
    {
      header: "Outstanding Balance",
      accessor: (row) => (
        <CurrencyDisplay
          amount={row.outstanding_balance}
          className={
            Number(row.outstanding_balance) > 0
              ? "font-medium text-amber-700"
              : "text-slate-600"
          }
        />
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Customers"
        description="Customer activity and purchasing summary from completed sales."
        actions={
          <Select
            value={preset}
            onChange={(e) => setPreset(e.target.value as DatePreset)}
            className="w-44"
            aria-label="Date range"
          >
            <option value="today">Today</option>
            <option value="yesterday">Yesterday</option>
            <option value="last_7_days">Last 7 days</option>
            <option value="last_30_days">Last 30 days</option>
            <option value="this_month">This month</option>
            <option value="previous_month">Previous month</option>
            <option value="this_year">This year</option>
          </Select>
        }
      />

      <Card className="border-sky-200 bg-sky-50/70">
        <CardContent className="flex items-start gap-3 p-4 text-sm text-sky-900">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
          <div>
            <p className="font-medium">Customer Directory API Limitation</p>
            <p className="mt-0.5 text-sky-800">
              The backend currently supports Walk-in Customer sales and customer
              analytics (<code className="rounded bg-sky-100 px-1 py-0.5 text-xs">/api/v1/reports/customers</code>).
              Dedicated customer CRUD endpoints (<code className="rounded bg-sky-100 px-1 py-0.5 text-xs">/api/v1/customers</code>)
              are not yet exposed by the API, so customer creation and editing
              are disabled.
            </p>
          </div>
        </CardContent>
      </Card>

      {isLoading && <TableSkeleton rows={4} />}

      {isError && (
        <ErrorState
          title="Unable to load customer analytics"
          message={extractErrorMessage(error)}
          onRetry={() => refetch()}
        />
      )}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard
              title="Active Customers"
              value={String(data.total_active_customers)}
              icon={Users}
            />
            <StatCard
              title="New Customers"
              value={String(data.new_customers)}
              subtitle="In selected period"
              icon={UserPlus}
            />
            <StatCard
              title="Returning Customers"
              value={String(data.returning_customers)}
              subtitle="Repeat orders in period"
              icon={Repeat}
            />
          </div>

          {data.top_customers.length === 0 ? (
            <EmptyState
              title="No customer orders in this period"
              description="Completed sales for walk-in and registered customers will appear here."
            />
          ) : (
            <DataTable
              columns={columns}
              data={data.top_customers}
              keyExtractor={(row) => row.customer_id ?? row.customer_name}
            />
          )}
        </>
      )}
    </div>
  );
}
