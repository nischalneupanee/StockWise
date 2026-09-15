import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, Plus, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { extractErrorMessage } from "@/api/client";
import { productsApi } from "@/api/products";
import { purchasesApi } from "@/api/purchases";
import { suppliersApi } from "@/api/suppliers";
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
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import type { PurchaseListItem, PurchaseStatus } from "@/types";

interface DraftLine {
  product_id: string;
  ordered_quantity: number;
  unit_cost: string;
}

export function PurchasesPage() {
  const { can } = useAuth();
  const canManage = can("purchases:manage");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<PurchaseStatus | "">("");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);

  const [supplierId, setSupplierId] = useState("");
  const [orderDate, setOrderDate] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([
    { product_id: "", ordered_quantity: 1, unit_cost: "0.00" },
  ]);

  const purchasesQuery = useQuery({
    queryKey: ["purchases", page, statusFilter, search],
    queryFn: () =>
      purchasesApi.list({
        page,
        page_size: 15,
        status: statusFilter || undefined,
        purchase_number: search || undefined,
      }),
  });

  const suppliersQuery = useQuery({
    queryKey: ["suppliers", "active"],
    queryFn: () => suppliersApi.list({ page_size: 100, status: "active" }),
    enabled: createOpen,
  });

  const productsQuery = useQuery({
    queryKey: ["products", "active"],
    queryFn: () => productsApi.list({ page_size: 100, status: "active" }),
    enabled: createOpen,
  });

  const createMutation = useMutation({
    mutationFn: () =>
      purchasesApi.create({
        supplier_id: supplierId,
        order_date: orderDate,
        notes: notes || undefined,
        items: lines.filter((l) => l.product_id),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      showSuccess(`Purchase order ${created.purchase_number} created.`);
      setCreateOpen(false);
      navigate(`/purchases/${created.id}`);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const columns: Column<PurchaseListItem>[] = [
    {
      header: "PO Number",
      accessor: (p) => (
        <span className="font-mono font-medium text-primary">
          {p.purchase_number}
        </span>
      ),
    },
    { header: "Supplier", accessor: (p) => p.supplier_name ?? "—" },
    {
      header: "Order Date",
      accessor: (p) => <DateDisplay value={p.order_date} />,
    },
    { header: "Status", accessor: (p) => <StatusBadge status={p.status} /> },
    {
      header: "Grand Total",
      className: "text-right",
      accessor: (p) => <CurrencyDisplay amount={p.grand_total} />,
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Purchases"
        description="Manage purchase orders and supplier goods receiving."
        actions={
          canManage && (
            <Button type="button" onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" />
              New Purchase Order
            </Button>
          )
        }
      />

      <div className="flex flex-wrap gap-3">
        <Input
          placeholder="Search by PO number..."
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="max-w-xs"
        />
        <Select
          aria-label="Filter by purchase status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as PurchaseStatus | "");
            setPage(1);
          }}
          className="w-48"
        >
          <option value="">All Statuses</option>
          <option value="DRAFT">Draft</option>
          <option value="ORDERED">Ordered</option>
          <option value="PARTIALLY_RECEIVED">Partially Received</option>
          <option value="RECEIVED">Received</option>
          <option value="CANCELLED">Cancelled</option>
        </Select>
      </div>

      {purchasesQuery.isLoading ? (
        <TableSkeleton />
      ) : purchasesQuery.isError ? (
        <ErrorState message={extractErrorMessage(purchasesQuery.error)} />
      ) : !purchasesQuery.data?.items.length ? (
        <EmptyState
          icon={ClipboardList}
          title="No purchase orders"
          description="Create a draft purchase order to restock inventory from a supplier."
        />
      ) : (
        <DataTable
          columns={columns}
          data={purchasesQuery.data.items}
          keyExtractor={(p) => p.id}
          page={purchasesQuery.data.page}
          totalPages={purchasesQuery.data.total_pages}
          total={purchasesQuery.data.total}
          onPageChange={setPage}
          onRowClick={(p) => navigate(`/purchases/${p.id}`)}
        />
      )}

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Draft Purchase Order"
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="po_sup">Supplier</Label>
              <Select
                id="po_sup"
                value={supplierId}
                onChange={(e) => setSupplierId(e.target.value)}
              >
                <option value="">Select supplier...</option>
                {suppliersQuery.data?.items.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="po_date">Order Date</Label>
              <Input
                id="po_date"
                type="date"
                value={orderDate}
                onChange={(e) => setOrderDate(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label>Line Items</Label>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  setLines((prev) => [
                    ...prev,
                    { product_id: "", ordered_quantity: 1, unit_cost: "0.00" },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" />
                Add Line
              </Button>
            </div>
            {lines.map((line, idx) => (
              <div key={idx} className="grid grid-cols-12 items-center gap-2">
                <div className="col-span-6">
                  <Select
                    value={line.product_id}
                    onChange={(e) => {
                      const prod = productsQuery.data?.items.find(
                        (p) => p.id === e.target.value,
                      );
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? {
                                ...item,
                                product_id: e.target.value,
                                unit_cost: prod?.purchase_price ?? item.unit_cost,
                              }
                            : item,
                        ),
                      );
                    }}
                  >
                    <option value="">Select product...</option>
                    {productsQuery.data?.items.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.sku} — {p.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="col-span-2">
                  <Input
                    type="number"
                    min={1}
                    value={line.ordered_quantity}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? { ...item, ordered_quantity: Number(e.target.value) }
                            : item,
                        ),
                      )
                    }
                  />
                </div>
                <div className="col-span-3">
                  <Input
                    value={line.unit_cost}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, unit_cost: e.target.value } : item,
                        ),
                      )
                    }
                  />
                </div>
                <div className="col-span-1 text-right">
                  {lines.length > 1 && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setLines((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="po_notes">Notes</Label>
            <Input
              id="po_notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setCreateOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={
                !supplierId ||
                lines.every((l) => !l.product_id) ||
                createMutation.isPending
              }
              onClick={() => createMutation.mutate()}
            >
              {createMutation.isPending ? "Creating..." : "Create Draft PO"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
