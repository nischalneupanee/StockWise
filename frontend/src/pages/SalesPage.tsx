import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus, Search, ShoppingCart } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { extractErrorMessage } from "@/api/client";
import { salesApi } from "@/api/sales";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { PaymentStatus, SaleListItem, SaleStatus } from "@/types";

export function SalesPage() {
  const navigate = useNavigate();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<SaleStatus | "">("");
  const [paymentFilter, setPaymentFilter] = useState<PaymentStatus | "">("");

  const query = useQuery({
    queryKey: ["sales", page, search, statusFilter, paymentFilter],
    queryFn: () =>
      salesApi.list({
        page,
        page_size: 15,
        search: search || undefined,
        status: statusFilter || undefined,
        payment_status: paymentFilter || undefined,
      }),
  });

  const columns: Column<SaleListItem>[] = [
    {
      header: "Invoice #",
      accessor: (s) => (
        <span className="font-mono font-medium text-primary">
          {s.invoice_number ?? "DRAFT"}
        </span>
      ),
    },
    { header: "Customer", accessor: (s) => s.customer_name ?? "Walk-in Customer" },
    {
      header: "Date",
      accessor: (s) => <DateDisplay value={s.completed_at ?? s.created_at} includeTime />,
    },
    { header: "Sale Status", accessor: (s) => <StatusBadge status={s.status} /> },
    {
      header: "Payment",
      accessor: (s) => <StatusBadge status={s.payment_status} />,
    },
    {
      header: "Total",
      className: "text-right",
      accessor: (s) => <CurrencyDisplay amount={s.grand_total} />,
    },
    {
      header: "Paid",
      className: "text-right",
      accessor: (s) => <CurrencyDisplay amount={s.amount_paid} />,
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Sales & POS"
        description="Process customer checkouts, view invoices, and manage payments & returns."
        actions={
          <Link to="/sales/new">
            <Button type="button">
              <Plus className="h-4 w-4" />
              New Sale / POS
            </Button>
          </Link>
        }
      />

      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Search by invoice # or customer..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Filter by sale status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as SaleStatus | "");
            setPage(1);
          }}
          className="w-44"
        >
          <option value="">All Sale Statuses</option>
          <option value="COMPLETED">Completed</option>
          <option value="DRAFT">Draft</option>
          <option value="PARTIALLY_RETURNED">Partially Returned</option>
          <option value="RETURNED">Returned</option>
          <option value="CANCELLED">Cancelled</option>
        </Select>
        <Select
          aria-label="Filter by payment status"
          value={paymentFilter}
          onChange={(e) => {
            setPaymentFilter(e.target.value as PaymentStatus | "");
            setPage(1);
          }}
          className="w-44"
        >
          <option value="">All Payment Statuses</option>
          <option value="PAID">Paid</option>
          <option value="PARTIALLY_PAID">Partially Paid</option>
          <option value="UNPAID">Unpaid</option>
          <option value="PARTIALLY_REFUNDED">Partially Refunded</option>
          <option value="REFUNDED">Refunded</option>
        </Select>
      </div>

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <ErrorState message={extractErrorMessage(query.error)} />
      ) : !query.data?.items.length ? (
        <EmptyState
          icon={ShoppingCart}
          title="No sales found"
          description="Create your first sale using the POS checkout."
          action={
            <Link to="/sales/new">
              <Button type="button">New Sale / POS</Button>
            </Link>
          }
        />
      ) : (
        <DataTable
          columns={columns}
          data={query.data.items}
          keyExtractor={(s) => s.id}
          page={query.data.page}
          totalPages={query.data.total_pages}
          total={query.data.total}
          onPageChange={setPage}
          onRowClick={(s) => navigate(`/sales/${s.id}`)}
        />
      )}
    </div>
  );
}
