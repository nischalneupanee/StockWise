import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useNavigate } from "react-router-dom";
import {
  Archive,
  ArchiveRestore,
  Edit2,
  Eye,
  Plus,
  Search,
  ShieldCheck,
} from "lucide-react";

import { extractErrorMessage } from "@/api/client";
import { customersApi } from "@/api/customers";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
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
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import type { Customer, EntityStatus } from "@/types";

const customerSchema = z.object({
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

type CustomerFormValues = z.infer<typeof customerSchema>;

export function CustomersPage() {
  const { can } = useAuth();
  const canCreate = can("customers:create");
  const canWrite = can("customers:write");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("active");
  const [sortBy, setSortBy] = useState<"name" | "created_at" | "status">("name");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("asc");

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Customer | null>(null);
  const [statusTarget, setStatusTarget] = useState<Customer | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["customers", { page, search, statusFilter, sortBy, sortOrder }],
    queryFn: () =>
      customersApi.list({
        page,
        page_size: 20,
        search: search || undefined,
        status: (statusFilter as EntityStatus) || undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
      }),
  });

  const form = useForm<CustomerFormValues>({
    resolver: zodResolver(customerSchema),
    defaultValues: {
      name: "",
      email: "",
      phone: "",
      address: "",
      notes: "",
    },
  });

  const openCreate = () => {
    setEditing(null);
    form.reset({ name: "", email: "", phone: "", address: "", notes: "" });
    setFormOpen(true);
  };

  const openEdit = (customer: Customer) => {
    setEditing(customer);
    form.reset({
      name: customer.name,
      email: customer.email ?? "",
      phone: customer.phone ?? "",
      address: customer.address ?? "",
      notes: customer.notes ?? "",
    });
    setFormOpen(true);
  };

  const saveMutation = useMutation({
    mutationFn: (values: CustomerFormValues) => {
      const payload = {
        name: values.name,
        email: values.email || undefined,
        phone: values.phone || undefined,
        address: values.address || undefined,
        notes: values.notes || undefined,
      };
      if (editing) {
        return customersApi.update(editing.id, payload);
      }
      return customersApi.create(payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      showSuccess(editing ? "Customer updated." : "Customer created.");
      setFormOpen(false);
      setEditing(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const statusMutation = useMutation({
    mutationFn: (customer: Customer) =>
      customersApi.updateStatus(
        customer.id,
        customer.status === "active" ? "archived" : "active",
      ),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      showSuccess(
        updated.status === "archived"
          ? "Customer archived. Historical sales are preserved."
          : "Customer restored to active.",
      );
      setStatusTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const columns: Column<Customer>[] = [
    {
      header: "Customer",
      accessor: (c) => (
        <div>
          <div className="flex items-center gap-1.5 font-medium text-foreground">
            {c.name}
            {c.is_walk_in && (
              <span className="inline-flex items-center gap-0.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                <ShieldCheck className="h-3 w-3" /> System
              </span>
            )}
          </div>
          {c.address && (
            <p className="truncate max-w-xs text-xs text-muted-foreground">
              {c.address}
            </p>
          )}
        </div>
      ),
    },
    {
      header: "Phone",
      accessor: (c) => c.phone || "—",
    },
    {
      header: "Email",
      accessor: (c) => c.email || "—",
    },
    {
      header: "Status",
      accessor: (c) => <StatusBadge status={c.status} />,
    },
    {
      header: "Created",
      accessor: (c) => <DateDisplay value={c.created_at} />,
    },
    {
      header: "",
      className: "text-right",
      accessor: (c) => (
        <div
          className="flex justify-end gap-1"
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate(`/customers/${c.id}`)}
            title="View customer details"
          >
            <Eye className="h-4 w-4" />
          </Button>
          {canWrite && (
            <>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => openEdit(c)}
                title="Edit customer"
              >
                <Edit2 className="h-4 w-4" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={c.is_walk_in}
                onClick={() => setStatusTarget(c)}
                title={
                  c.is_walk_in
                    ? "Walk-in Customer cannot be archived"
                    : c.status === "active"
                      ? "Archive customer"
                      : "Restore customer"
                }
              >
                {c.status === "active" ? (
                  <Archive className="h-4 w-4 text-amber-600" />
                ) : (
                  <ArchiveRestore className="h-4 w-4 text-emerald-600" />
                )}
              </Button>
            </>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Customers"
        description="Manage customer profiles, contact details, and purchase history."
        actions={
          canCreate ? (
            <Button onClick={openCreate}>
              <Plus className="mr-1.5 h-4 w-4" />
              Add Customer
            </Button>
          ) : undefined
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search by name, phone, or email..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="pl-9"
          />
        </div>
        <Select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="w-40"
          aria-label="Customer status filter"
        >
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="">All Statuses</option>
        </Select>
        <Select
          value={`${sortBy}:${sortOrder}`}
          onChange={(e) => {
            const [col, ord] = e.target.value.split(":") as [
              "name" | "created_at" | "status",
              "asc" | "desc",
            ];
            setSortBy(col);
            setSortOrder(ord);
            setPage(1);
          }}
          className="w-44"
          aria-label="Sort customers"
        >
          <option value="name:asc">Name (A-Z)</option>
          <option value="name:desc">Name (Z-A)</option>
          <option value="created_at:desc">Newest First</option>
          <option value="created_at:asc">Oldest First</option>
        </Select>
      </div>

      {isLoading && <TableSkeleton rows={5} />}

      {isError && (
        <ErrorState
          title="Unable to load customers"
          message={extractErrorMessage(error)}
          onRetry={() => refetch()}
        />
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          title="No customers found"
          description="Create a customer profile or adjust your search filters."
          action={
            canCreate ? (
              <Button onClick={openCreate}>
                <Plus className="mr-1.5 h-4 w-4" />
                Add Customer
              </Button>
            ) : undefined
          }
        />
      )}

      {data && data.items.length > 0 && (
        <DataTable
          columns={columns}
          data={data.items}
          keyExtractor={(c) => c.id}
          page={data.page}
          totalPages={data.total_pages}
          total={data.total}
          onPageChange={setPage}
          onRowClick={(c) => navigate(`/customers/${c.id}`)}
        />
      )}

      <Dialog
        open={formOpen}
        onClose={() => {
          setFormOpen(false);
          setEditing(null);
        }}
        title={editing ? "Edit Customer" : "Add Customer"}
        description={
          editing
            ? "Update customer contact information."
            : "Register a new customer for your business."
        }
      >
        <form
          onSubmit={form.handleSubmit((v) => saveMutation.mutate(v))}
          className="space-y-4"
        >
          <div>
            <Label htmlFor="cust-name">Full Name</Label>
            <Input
              id="cust-name"
              disabled={Boolean(editing?.is_walk_in)}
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
              <Label htmlFor="cust-phone">Phone (optional)</Label>
              <Input id="cust-phone" {...form.register("phone")} />
              {form.formState.errors.phone && (
                <p className="mt-1 text-xs text-rose-600">
                  {form.formState.errors.phone.message}
                </p>
              )}
            </div>
            <div>
              <Label htmlFor="cust-email">Email (optional)</Label>
              <Input
                id="cust-email"
                type="email"
                {...form.register("email")}
              />
              {form.formState.errors.email && (
                <p className="mt-1 text-xs text-rose-600">
                  {form.formState.errors.email.message}
                </p>
              )}
            </div>
          </div>
          <div>
            <Label htmlFor="cust-address">Address (optional)</Label>
            <Input id="cust-address" {...form.register("address")} />
          </div>
          <div>
            <Label htmlFor="cust-notes">Notes (optional)</Label>
            <Input id="cust-notes" {...form.register("notes")} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setFormOpen(false);
                setEditing(null);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending
                ? "Saving..."
                : editing
                  ? "Save Changes"
                  : "Create Customer"}
            </Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={Boolean(statusTarget)}
        onClose={() => setStatusTarget(null)}
        title={
          statusTarget?.status === "active"
            ? "Archive Customer"
            : "Restore Customer"
        }
        description={
          statusTarget?.status === "active"
            ? `Archiving ${statusTarget?.name} hides them from new sales while preserving all historical invoices and sales records.`
            : `Restore ${statusTarget?.name} so they can be selected in new sales?`
        }
        confirmLabel={statusTarget?.status === "active" ? "Archive" : "Restore"}
        destructive={statusTarget?.status === "active"}
        loading={statusMutation.isPending}
        onConfirm={() => {
          if (statusTarget) statusMutation.mutate(statusTarget);
        }}
      />
    </div>
  );
}
