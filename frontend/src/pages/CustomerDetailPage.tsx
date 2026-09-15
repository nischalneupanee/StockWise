import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  Banknote,
  Edit2,
  Mail,
  MapPin,
  Phone,
  ShoppingBag,
  TrendingUp,
} from "lucide-react";

import { extractErrorMessage } from "@/api/client";
import { customersApi } from "@/api/customers";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatCard } from "@/components/shared/StatCard";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/hooks/useAuth";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import type { CustomerPurchaseHistoryItem } from "@/types";
import { formatCurrency } from "@/utils/format";

const editCustomerSchema = z.object({
  name: z.string().trim().min(1, "Customer name is required").max(150),
  email: z
    .string()
    .trim()
    .email("Enter a valid email address")
    .or(z.literal("")),
  phone: z.string().trim().max(30).optional(),
  address: z.string().trim().max(500).optional(),
  notes: z.string().trim().max(2000).optional(),
});

type EditCustomerValues = z.infer<typeof editCustomerSchema>;

export function CustomerDetailPage() {
  const { customerId } = useParams<{ customerId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const { showSuccess, showError } = useToast();
  const { currencyCode, currencySymbol } = useBusinessSettings();

  const canWrite = can("customers:write");
  const canViewFinancials = can("reports:read");

  const [historyPage, setHistoryPage] = useState(1);
  const [editOpen, setEditOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);

  const customerQuery = useQuery({
    queryKey: ["customers", customerId],
    queryFn: () => customersApi.get(customerId!),
    enabled: Boolean(customerId),
  });

  const historyQuery = useQuery({
    queryKey: ["customers", customerId, "history", historyPage],
    queryFn: () =>
      customersApi.history(customerId!, { page: historyPage, page_size: 15 }),
    enabled: Boolean(customerId) && canViewFinancials,
  });

  const form = useForm<EditCustomerValues>({
    resolver: zodResolver(editCustomerSchema),
  });

  const updateMutation = useMutation({
    mutationFn: (values: EditCustomerValues) =>
      customersApi.update(customerId!, {
        name: values.name,
        email: values.email || undefined,
        phone: values.phone || undefined,
        address: values.address || undefined,
        notes: values.notes || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      showSuccess("Customer updated.");
      setEditOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const statusMutation = useMutation({
    mutationFn: () => {
      const current = customerQuery.data;
      if (!current) throw new Error("Customer not loaded");
      return customersApi.updateStatus(
        current.id,
        current.status === "active" ? "archived" : "active",
      );
    },
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      showSuccess(
        updated.status === "archived"
          ? "Customer archived. Historical sales are preserved."
          : "Customer restored to active.",
      );
      setArchiveOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  if (customerQuery.isLoading) {
    return <TableSkeleton rows={6} />;
  }

  if (customerQuery.isError || !customerQuery.data) {
    return (
      <ErrorState
        title="Unable to load customer"
        message={extractErrorMessage(customerQuery.error)}
        onRetry={() => customerQuery.refetch()}
      />
    );
  }

  const customer = customerQuery.data;
  const stats = historyQuery.data?.statistics;
  const recentSales = historyQuery.data?.recent_sales;

  const openEdit = () => {
    form.reset({
      name: customer.name,
      email: customer.email ?? "",
      phone: customer.phone ?? "",
      address: customer.address ?? "",
      notes: customer.notes ?? "",
    });
    setEditOpen(true);
  };

  const saleColumns: Column<CustomerPurchaseHistoryItem>[] = [
    {
      header: "Invoice #",
      accessor: (s) => (
        <span className="font-mono font-medium text-foreground">
          {s.invoice_number || "—"}
        </span>
      ),
    },
    {
      header: "Date",
      accessor: (s) => (
        <DateDisplay value={s.completed_at || s.created_at} includeTime />
      ),
    },
    {
      header: "Status",
      accessor: (s) => <StatusBadge status={s.status} />,
    },
    {
      header: "Payment",
      accessor: (s) => <StatusBadge status={s.payment_status} />,
    },
    {
      header: "Total",
      className: "text-right",
      accessor: (s) => (
        <CurrencyDisplay amount={s.grand_total} className="font-medium" />
      ),
    },
    {
      header: "Outstanding",
      className: "text-right",
      accessor: (s) => (
        <CurrencyDisplay
          amount={s.outstanding_balance}
          className={
            Number(s.outstanding_balance) > 0
              ? "font-medium text-amber-700"
              : "text-muted-foreground"
          }
        />
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/customers"
          className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Customers
        </Link>
        <PageHeader
          title={customer.name}
          description={
            customer.is_walk_in
              ? "Default system Walk-in Customer for counter sales."
              : "Customer profile and historical sales summary."
          }
          actions={
            canWrite ? (
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={openEdit}>
                  <Edit2 className="mr-1.5 h-4 w-4" />
                  Edit
                </Button>
                {!customer.is_walk_in && (
                  <Button
                    variant={
                      customer.status === "active" ? "destructive" : "default"
                    }
                    onClick={() => setArchiveOpen(true)}
                  >
                    {customer.status === "active" ? (
                      <>
                        <Archive className="mr-1.5 h-4 w-4" />
                        Archive
                      </>
                    ) : (
                      <>
                        <ArchiveRestore className="mr-1.5 h-4 w-4" />
                        Restore
                      </>
                    )}
                  </Button>
                )}
              </div>
            ) : undefined
          }
        />
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="text-base">Contact & Profile</CardTitle>
            <StatusBadge status={customer.status} />
          </div>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3 text-sm">
          <div className="flex items-start gap-2">
            <Phone className="mt-0.5 h-4 w-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">Phone</p>
              <p className="font-medium">{customer.phone || "—"}</p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <Mail className="mt-0.5 h-4 w-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">Email</p>
              <p className="font-medium">{customer.email || "—"}</p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <MapPin className="mt-0.5 h-4 w-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">Address</p>
              <p className="font-medium">{customer.address || "—"}</p>
            </div>
          </div>
          {customer.notes && (
            <div className="sm:col-span-3 rounded-md bg-slate-50 p-3 text-xs text-slate-700">
              <span className="font-semibold">Notes:</span> {customer.notes}
            </div>
          )}
        </CardContent>
      </Card>

      {canViewFinancials && (
        <>
          {historyQuery.isLoading ? (
            <TableSkeleton rows={4} />
          ) : historyQuery.isError ? (
            <ErrorState
              title="Unable to load customer purchase history"
              message={extractErrorMessage(historyQuery.error)}
              onRetry={() => historyQuery.refetch()}
            />
          ) : stats && recentSales ? (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <StatCard
                  title="Completed Orders"
                  value={String(stats.total_completed_sales)}
                  subtitle={
                    stats.last_purchase_at
                      ? `Last: ${stats.last_purchase_at.slice(0, 10)}`
                      : "No completed orders"
                  }
                  icon={ShoppingBag}
                />
                <StatCard
                  title="Net Sales"
                  value={formatCurrency(
                    stats.net_sales_total,
                    currencyCode,
                    currencySymbol,
                  )}
                  subtitle={`Gross: ${formatCurrency(stats.gross_sales_total, currencyCode, currencySymbol)}`}
                  icon={TrendingUp}
                />
                <StatCard
                  title="Payments Collected"
                  value={formatCurrency(
                    stats.payments_collected_total,
                    currencyCode,
                    currencySymbol,
                  )}
                  subtitle={`Refunds: ${formatCurrency(stats.refunds_recorded_total, currencyCode, currencySymbol)}`}
                  icon={Banknote}
                />
                <StatCard
                  title="Outstanding Balance"
                  value={formatCurrency(
                    stats.outstanding_balance_total,
                    currencyCode,
                    currencySymbol,
                  )}
                  subtitle={`Avg order: ${formatCurrency(stats.average_order_value, currencyCode, currencySymbol)}`}
                />
              </div>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    Purchase & Invoice History
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {recentSales.items.length === 0 ? (
                    <EmptyState
                      title="No purchase history"
                      description="Completed and cancelled invoices for this customer will appear here."
                    />
                  ) : (
                    <DataTable
                      columns={saleColumns}
                      data={recentSales.items}
                      keyExtractor={(s) => s.id}
                      page={recentSales.page}
                      totalPages={recentSales.total_pages}
                      total={recentSales.total}
                      onPageChange={setHistoryPage}
                      onRowClick={(s) => navigate(`/sales/${s.id}`)}
                    />
                  )}
                </CardContent>
              </Card>
            </>
          ) : null}
        </>
      )}

      <Dialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="Edit Customer"
      >
        <form
          onSubmit={form.handleSubmit((v) => updateMutation.mutate(v))}
          className="space-y-4"
        >
          <div>
            <Label htmlFor="detail-cust-name">Full Name</Label>
            <Input
              id="detail-cust-name"
              disabled={customer.is_walk_in}
              {...form.register("name")}
            />
            {form.formState.errors.name && (
              <p className="mt-1 text-xs text-rose-600">
                {form.formState.errors.name.message}
              </p>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="detail-cust-phone">Phone</Label>
              <Input id="detail-cust-phone" {...form.register("phone")} />
            </div>
            <div>
              <Label htmlFor="detail-cust-email">Email</Label>
              <Input
                id="detail-cust-email"
                type="email"
                {...form.register("email")}
              />
            </div>
          </div>
          <div>
            <Label htmlFor="detail-cust-address">Address</Label>
            <Input id="detail-cust-address" {...form.register("address")} />
          </div>
          <div>
            <Label htmlFor="detail-cust-notes">Notes</Label>
            <Input id="detail-cust-notes" {...form.register("notes")} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setEditOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={updateMutation.isPending}>
              {updateMutation.isPending ? "Saving..." : "Save Changes"}
            </Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={archiveOpen}
        onClose={() => setArchiveOpen(false)}
        title={
          customer.status === "active"
            ? "Archive Customer"
            : "Restore Customer"
        }
        description={
          customer.status === "active"
            ? `Archiving ${customer.name} prevents selection on new sales while preserving all historical invoices.`
            : `Restore ${customer.name} to active status?`
        }
        confirmLabel={customer.status === "active" ? "Archive" : "Restore"}
        destructive={customer.status === "active"}
        loading={statusMutation.isPending}
        onConfirm={() => statusMutation.mutate()}
      />
    </div>
  );
}
