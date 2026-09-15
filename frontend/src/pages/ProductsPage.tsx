import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Edit2, Package, Plus, RotateCcw, Search } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { categoriesApi } from "@/api/categories";
import { extractErrorMessage } from "@/api/client";
import { productsApi } from "@/api/products";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable, type Column } from "@/components/shared/DataTable";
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
import type { EntityStatus, Product } from "@/types";

const productSchema = z.object({
  name: z.string().min(1, "Product name is required.").max(200),
  sku: z.string().min(1, "SKU is required.").max(64),
  barcode: z.string().max(64).optional(),
  category_id: z.string().optional(),
  purchase_price: z.string().regex(/^\d+(\.\d{1,2})?$/, "Valid cost required."),
  selling_price: z.string().regex(/^\d+(\.\d{1,2})?$/, "Valid price required."),
  min_stock_threshold: z.coerce.number().int().min(0),
  unit: z.string().min(1).max(30),
  description: z.string().max(2000).optional(),
  opening_stock: z.coerce.number().int().min(0).optional(),
});

type ProductFormValues = z.infer<typeof productSchema>;

export function ProductsPage() {
  const { can } = useAuth();
  const canWrite = can("products:write");
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<EntityStatus | "">("active");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Product | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<Product | null>(null);

  const productsQuery = useQuery({
    queryKey: ["products", page, search, statusFilter, categoryFilter],
    queryFn: () =>
      productsApi.list({
        page,
        page_size: 15,
        search: search || undefined,
        status: statusFilter || undefined,
        category_id: categoryFilter || undefined,
      }),
  });

  const categoriesQuery = useQuery({
    queryKey: ["categories", "active"],
    queryFn: () => categoriesApi.list({ page_size: 100, status: "active" }),
  });

  const form = useForm<ProductFormValues>({
    resolver: zodResolver(productSchema),
    defaultValues: {
      unit: "pcs",
      min_stock_threshold: 10,
      opening_stock: 0,
      purchase_price: "0.00",
      selling_price: "0.00",
    },
  });

  const openCreate = () => {
    setEditing(null);
    form.reset({
      name: "",
      sku: "",
      barcode: "",
      category_id: "",
      purchase_price: "0.00",
      selling_price: "0.00",
      min_stock_threshold: 10,
      unit: "pcs",
      description: "",
      opening_stock: 0,
    });
    setDialogOpen(true);
  };

  const openEdit = (p: Product) => {
    setEditing(p);
    form.reset({
      name: p.name,
      sku: p.sku,
      barcode: p.barcode ?? "",
      category_id: p.category_id ?? "",
      purchase_price: p.purchase_price,
      selling_price: p.selling_price,
      min_stock_threshold: p.min_stock_threshold,
      unit: p.unit,
      description: p.description ?? "",
    });
    setDialogOpen(true);
  };

  const saveMutation = useMutation({
    mutationFn: async (values: ProductFormValues) => {
      if (editing) {
        return productsApi.update(editing.id, {
          name: values.name,
          sku: values.sku,
          barcode: values.barcode || undefined,
          category_id: values.category_id || undefined,
          purchase_price: values.purchase_price,
          selling_price: values.selling_price,
          min_stock_threshold: values.min_stock_threshold,
          unit: values.unit,
          description: values.description || undefined,
        });
      }
      return productsApi.create({
        name: values.name,
        sku: values.sku,
        barcode: values.barcode || undefined,
        category_id: values.category_id || undefined,
        purchase_price: values.purchase_price,
        selling_price: values.selling_price,
        min_stock_threshold: values.min_stock_threshold,
        unit: values.unit,
        description: values.description || undefined,
        opening_stock: values.opening_stock ?? 0,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      showSuccess(editing ? "Product updated." : "Product created.");
      setDialogOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: EntityStatus }) =>
      productsApi.updateStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      showSuccess("Product status updated.");
      setArchiveTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const columns: Column<Product>[] = [
    {
      header: "Product",
      accessor: (p) => (
        <div>
          <p className="font-medium text-foreground">{p.name}</p>
          <p className="font-mono text-xs text-muted-foreground">{p.sku}</p>
        </div>
      ),
    },
    {
      header: "Category",
      accessor: (p) => p.category_name ?? "Uncategorized",
    },
    {
      header: "Cost",
      className: "text-right",
      accessor: (p) => <CurrencyDisplay amount={p.purchase_price} />,
    },
    {
      header: "Selling Price",
      className: "text-right",
      accessor: (p) => <CurrencyDisplay amount={p.selling_price} />,
    },
    {
      header: "Stock",
      className: "text-right tabular-nums",
      accessor: (p) => (
        <div className="flex items-center justify-end gap-2">
          <span>
            {p.current_stock} {p.unit}
          </span>
          <StatusBadge status={p.stock_status} />
        </div>
      ),
    },
    {
      header: "Status",
      accessor: (p) => <StatusBadge status={p.status} />,
    },
    ...(canWrite
      ? [
          {
            header: "Actions",
            className: "text-right",
            accessor: (p: Product) => (
              <div className="flex justify-end gap-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => openEdit(p)}
                  aria-label={`Edit ${p.name}`}
                >
                  <Edit2 className="h-3.5 w-3.5" />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setArchiveTarget(p)}
                  aria-label={
                    p.status === "active"
                      ? `Archive ${p.name}`
                      : `Restore ${p.name}`
                  }
                >
                  {p.status === "active" ? (
                    <Archive className="h-3.5 w-3.5 text-rose-600" />
                  ) : (
                    <RotateCcw className="h-3.5 w-3.5 text-emerald-600" />
                  )}
                </Button>
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Products"
        description="Manage product catalog, SKUs, pricing, and reorder thresholds."
        actions={
          canWrite && (
            <Button type="button" onClick={openCreate}>
              <Plus className="h-4 w-4" />
              Add Product
            </Button>
          )
        }
      />

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Search by name, SKU, or barcode..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Filter by category"
          value={categoryFilter}
          onChange={(e) => {
            setCategoryFilter(e.target.value);
            setPage(1);
          }}
          className="w-44"
        >
          <option value="">All Categories</option>
          {categoriesQuery.data?.items.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as EntityStatus | "");
            setPage(1);
          }}
          className="w-36"
        >
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="">All Statuses</option>
        </Select>
      </div>

      {productsQuery.isLoading ? (
        <TableSkeleton />
      ) : productsQuery.isError ? (
        <ErrorState
          message={extractErrorMessage(productsQuery.error)}
          onRetry={() => productsQuery.refetch()}
        />
      ) : !productsQuery.data?.items.length ? (
        <EmptyState
          icon={Package}
          title="No products found"
          description="Create your first product or adjust your search filters."
          action={
            canWrite && (
              <Button type="button" onClick={openCreate}>
                Add Product
              </Button>
            )
          }
        />
      ) : (
        <DataTable
          columns={columns}
          data={productsQuery.data.items}
          keyExtractor={(p) => p.id}
          page={productsQuery.data.page}
          totalPages={productsQuery.data.total_pages}
          total={productsQuery.data.total}
          onPageChange={setPage}
        />
      )}

      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title={editing ? "Edit Product" : "Create Product"}
        description={
          editing
            ? "Stock quantities can only be modified through Inventory Adjustments."
            : "Optional opening stock creates an OPENING_STOCK ledger movement."
        }
      >
        <form
          onSubmit={form.handleSubmit((v) => saveMutation.mutate(v))}
          className="space-y-4"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="prod_name">Product Name</Label>
              <Input id="prod_name" {...form.register("name")} />
              {form.formState.errors.name && (
                <p className="text-xs text-rose-600">
                  {form.formState.errors.name.message}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_sku">SKU</Label>
              <Input id="prod_sku" {...form.register("sku")} />
              {form.formState.errors.sku && (
                <p className="text-xs text-rose-600">
                  {form.formState.errors.sku.message}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_barcode">Barcode (Optional)</Label>
              <Input id="prod_barcode" {...form.register("barcode")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_cat">Category</Label>
              <Select id="prod_cat" {...form.register("category_id")}>
                <option value="">Uncategorized</option>
                {categoriesQuery.data?.items.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_unit">Unit</Label>
              <Input id="prod_unit" {...form.register("unit")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_cost">Purchase Cost</Label>
              <Input id="prod_cost" {...form.register("purchase_price")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_price">Selling Price</Label>
              <Input id="prod_price" {...form.register("selling_price")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="prod_thresh">Low-Stock Threshold</Label>
              <Input
                id="prod_thresh"
                type="number"
                {...form.register("min_stock_threshold")}
              />
            </div>
            {!editing && (
              <div className="space-y-1.5">
                <Label htmlFor="prod_open">Opening Stock</Label>
                <Input
                  id="prod_open"
                  type="number"
                  {...form.register("opening_stock")}
                />
              </div>
            )}
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? "Saving..." : "Save Product"}
            </Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={Boolean(archiveTarget)}
        onClose={() => setArchiveTarget(null)}
        onConfirm={() => {
          if (!archiveTarget) return;
          statusMutation.mutate({
            id: archiveTarget.id,
            status: archiveTarget.status === "active" ? "archived" : "active",
          });
        }}
        title={
          archiveTarget?.status === "active" ? "Archive Product" : "Restore Product"
        }
        description={
          archiveTarget?.status === "active"
            ? `Archive "${archiveTarget?.name}"? Historical sales and inventory movements will be preserved.`
            : `Restore "${archiveTarget?.name}" to active catalog?`
        }
        confirmLabel={archiveTarget?.status === "active" ? "Archive" : "Restore"}
        destructive={archiveTarget?.status === "active"}
        loading={statusMutation.isPending}
      />
    </div>
  );
}
