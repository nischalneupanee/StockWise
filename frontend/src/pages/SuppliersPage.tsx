import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Edit2, Eye, History, Plus, Truck } from "lucide-react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";

import { extractErrorMessage } from "@/api/client";
import { purchasesApi } from "@/api/purchases";
import { suppliersApi } from "@/api/suppliers";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Supplier } from "@/types";

const supplierSchema = z.object({
  name: z.string().min(1, "Supplier name is required.").max(150),
  contact_person: z.string().max(120).optional(),
  email: z.string().email("Invalid email.").optional().or(z.literal("")),
  phone: z.string().max(30).optional(),
  address: z.string().max(1000).optional(),
  tax_reference: z.string().max(60).optional(),
});

type SupplierValues = z.infer<typeof supplierSchema>;

export function SuppliersPage() {
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Supplier | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<Supplier | null>(null);
  const [historyTarget, setHistoryTarget] = useState<Supplier | null>(null);

  const query = useQuery({
    queryKey: ["suppliers", page, search],
    queryFn: () =>
      suppliersApi.list({ page, page_size: 20, search: search || undefined }),
  });

  const historyQuery = useQuery({
    queryKey: ["suppliers", historyTarget?.id, "history"],
    queryFn: () => purchasesApi.supplierHistory(historyTarget!.id),
    enabled: Boolean(historyTarget),
  });

  const form = useForm<SupplierValues>({ resolver: zodResolver(supplierSchema) });

  const saveMutation = useMutation({
    mutationFn: (values: SupplierValues) => {
      const payload = { ...values, email: values.email || undefined };
      return editing
        ? suppliersApi.update(editing.id, payload)
        : suppliersApi.create(payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      showSuccess(editing ? "Supplier updated." : "Supplier created.");
      setDialogOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const archiveMutation = useMutation({
    mutationFn: (id: string) => suppliersApi.archive(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      showSuccess("Supplier archived.");
      setArchiveTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const columns: Column<Supplier>[] = [
    {
      header: "Supplier",
      accessor: (s) => (
        <div>
          <p className="font-medium">{s.name}</p>
          {s.contact_person && (
            <p className="text-xs text-muted-foreground">{s.contact_person}</p>
          )}
        </div>
      ),
    },
    {
      header: "Contact",
      accessor: (s) => (
        <div className="text-xs">
          <p>{s.phone || "—"}</p>
          <p className="text-muted-foreground">{s.email || "—"}</p>
        </div>
      ),
    },
    {
      header: "Outstanding Payable",
      className: "text-right",
      accessor: (s) => (
        <CurrencyDisplay amount={s.outstanding_payable ?? "0.00"} />
      ),
    },
    {
      header: "Last Purchase",
      accessor: (s) =>
        s.last_purchase_date ? (
          <DateDisplay value={s.last_purchase_date} />
        ) : (
          "—"
        ),
    },
    {
      header: "Status",
      accessor: (s) => <StatusBadge status={s.status} />,
    },
    {
      header: "Actions",
      className: "text-right",
      accessor: (s) => (
        <div className="flex justify-end gap-1">
          <Link to={`/suppliers/${s.id}`}>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label={`View financials for ${s.name}`}
            >
              <Eye className="h-3.5 w-3.5" />
            </Button>
          </Link>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setHistoryTarget(s)}
            aria-label={`Purchase history for ${s.name}`}
          >
            <History className="h-3.5 w-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setEditing(s);
              form.reset({
                name: s.name,
                contact_person: s.contact_person ?? "",
                email: s.email ?? "",
                phone: s.phone ?? "",
                address: s.address ?? "",
                tax_reference: s.tax_reference ?? "",
              });
              setDialogOpen(true);
            }}
          >
            <Edit2 className="h-3.5 w-3.5" />
          </Button>
          {s.status === "active" && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setArchiveTarget(s)}
            >
              <Archive className="h-3.5 w-3.5 text-rose-600" />
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Suppliers"
        description="Manage vendor contacts and view supplier purchase history."
        actions={
          <Button
            type="button"
            onClick={() => {
              setEditing(null);
              form.reset({
                name: "",
                contact_person: "",
                email: "",
                phone: "",
                address: "",
                tax_reference: "",
              });
              setDialogOpen(true);
            }}
          >
            <Plus className="h-4 w-4" />
            Add Supplier
          </Button>
        }
      />

      <Input
        placeholder="Search suppliers by name, contact, email, or phone..."
        value={search}
        onChange={(e) => {
          setSearch(e.target.value);
          setPage(1);
        }}
        className="max-w-md"
      />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <ErrorState
          message={extractErrorMessage(query.error)}
          onRetry={() => query.refetch()}
        />
      ) : !query.data?.items.length ? (
        <EmptyState
          icon={Truck}
          title="No suppliers found"
          description="Add a supplier to begin creating purchase orders."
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
        />
      )}

      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title={editing ? "Edit Supplier" : "Create Supplier"}
      >
        <form
          onSubmit={form.handleSubmit((v) => saveMutation.mutate(v))}
          className="space-y-4"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="sup_name">Supplier Name</Label>
              <Input id="sup_name" {...form.register("name")} />
              {form.formState.errors.name && (
                <p className="text-xs text-rose-600">
                  {form.formState.errors.name.message}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sup_cp">Contact Person</Label>
              <Input id="sup_cp" {...form.register("contact_person")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sup_phone">Phone</Label>
              <Input id="sup_phone" {...form.register("phone")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sup_email">Email</Label>
              <Input id="sup_email" type="email" {...form.register("email")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sup_tax">Tax Reference</Label>
              <Input id="sup_tax" {...form.register("tax_reference")} />
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="sup_addr">Address</Label>
              <Input id="sup_addr" {...form.register("address")} />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? "Saving..." : "Save"}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(historyTarget)}
        onClose={() => setHistoryTarget(null)}
        title={`Purchase History — ${historyTarget?.name ?? ""}`}
        maxWidthClass="max-w-2xl"
      >
        {historyQuery.isLoading ? (
          <TableSkeleton rows={3} />
        ) : historyQuery.isError ? (
          <ErrorState message={extractErrorMessage(historyQuery.error)} />
        ) : !historyQuery.data?.items.length ? (
          <p className="text-sm text-muted-foreground">
            No purchase orders recorded for this supplier yet.
          </p>
        ) : (
          <DataTable
            columns={[
              { header: "PO #", accessor: (p) => p.purchase_number },
              { header: "Order Date", accessor: (p) => p.order_date },
              { header: "Status", accessor: (p) => <StatusBadge status={p.status} /> },
              {
                header: "Total",
                className: "text-right",
                accessor: (p) => <CurrencyDisplay amount={p.grand_total} />,
              },
            ]}
            data={historyQuery.data.items}
            keyExtractor={(p) => p.id}
          />
        )}
      </Dialog>

      <ConfirmDialog
        open={Boolean(archiveTarget)}
        onClose={() => setArchiveTarget(null)}
        onConfirm={() => archiveTarget && archiveMutation.mutate(archiveTarget.id)}
        title="Archive Supplier"
        description={`Archive "${archiveTarget?.name}"? Historical purchase orders will remain accessible.`}
        confirmLabel="Archive"
        destructive
        loading={archiveMutation.isPending}
      />
    </div>
  );
}
