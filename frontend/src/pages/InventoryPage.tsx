import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpDown, Boxes } from "lucide-react";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { inventoryApi } from "@/api/inventory";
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
import type { InventoryMovement, InventoryOverviewItem } from "@/types";
import { cn } from "@/utils/cn";

type TabKey = "overview" | "low_stock" | "out_of_stock" | "movements";

export function InventoryPage() {
  const { can } = useAuth();
  const canAdjust = can("inventory:adjust");
  const canMovements = can("inventory:movements:read");
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<TabKey>("overview");
  const [page, setPage] = useState(1);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [selectedProduct, setSelectedProduct] =
    useState<InventoryOverviewItem | null>(null);
  const [mode, setMode] = useState<"INCREASE" | "DECREASE" | "SET">("INCREASE");
  const [quantity, setQuantity] = useState("1");
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [idemKey, setIdemKey] = useState("");

  const overviewQuery = useQuery({
    queryKey: ["inventory", tab, page],
    queryFn: () => {
      if (tab === "low_stock") return inventoryApi.lowStock({ page, page_size: 20 });
      if (tab === "out_of_stock")
        return inventoryApi.outOfStock({ page, page_size: 20 });
      return inventoryApi.overview({ page, page_size: 20 });
    },
    enabled: tab !== "movements",
  });

  const movementsQuery = useQuery({
    queryKey: ["inventory", "movements", page],
    queryFn: () => inventoryApi.movements({ page, page_size: 20 }),
    enabled: tab === "movements" && canMovements,
  });

  const adjustMutation = useMutation({
    mutationFn: () =>
      inventoryApi.adjustStock(
        {
          product_id: selectedProduct!.product_id,
          mode,
          quantity: Number(quantity),
          reason,
        },
        idemKey,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess("Stock adjusted and ledger movement recorded.");
      setAdjustOpen(false);
      setConfirming(false);
    },
    onError: (err) => {
      showError(extractErrorMessage(err));
      setConfirming(false);
    },
  });

  const openAdjust = (item: InventoryOverviewItem) => {
    setSelectedProduct(item);
    setMode("INCREASE");
    setQuantity("1");
    setReason("");
    setConfirming(false);
    setIdemKey(newIdempotencyKey());
    setAdjustOpen(true);
  };

  const overviewColumns: Column<InventoryOverviewItem>[] = [
    {
      header: "Product",
      accessor: (i) => (
        <div>
          <p className="font-medium">{i.name}</p>
          <p className="font-mono text-xs text-muted-foreground">{i.sku}</p>
        </div>
      ),
    },
    { header: "Category", accessor: (i) => i.category_name ?? "Uncategorized" },
    {
      header: "Stock",
      className: "text-right tabular-nums",
      accessor: (i) => `${i.current_stock} ${i.unit}`,
    },
    {
      header: "Threshold",
      className: "text-right tabular-nums",
      accessor: (i) => i.min_stock_threshold,
    },
    ...(can("inventory:valuation:read")
      ? [
          {
            header: "Purchase Cost",
            className: "text-right",
            accessor: (i: InventoryOverviewItem) => (
              <CurrencyDisplay amount={i.purchase_price} />
            ),
          },
        ]
      : []),
    {
      header: "Status",
      accessor: (i) => <StatusBadge status={i.stock_status} />,
    },
    ...(canAdjust
      ? [
          {
            header: "Action",
            className: "text-right",
            accessor: (i: InventoryOverviewItem) => (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => openAdjust(i)}
              >
                <ArrowUpDown className="h-3.5 w-3.5" />
                Adjust
              </Button>
            ),
          },
        ]
      : []),
  ];

  const movementColumns: Column<InventoryMovement>[] = [
    {
      header: "Timestamp",
      accessor: (m) => <DateDisplay value={m.created_at} includeTime />,
    },
    {
      header: "Product",
      accessor: (m) => (
        <div>
          <p className="font-medium">{m.product_name ?? "—"}</p>
          <p className="font-mono text-xs text-muted-foreground">
            {m.product_sku ?? ""}
          </p>
        </div>
      ),
    },
    { header: "Type", accessor: (m) => <StatusBadge status={m.movement_type} /> },
    {
      header: "Delta",
      className: "text-right tabular-nums font-medium",
      accessor: (m) => (
        <span className={m.quantity_change > 0 ? "text-emerald-600" : "text-rose-600"}>
          {m.quantity_change > 0 ? `+${m.quantity_change}` : m.quantity_change}
        </span>
      ),
    },
    {
      header: "Before → After",
      className: "text-right tabular-nums",
      accessor: (m) => `${m.previous_quantity} → ${m.new_quantity}`,
    },
    { header: "Reason", accessor: (m) => m.reason || "—" },
  ];

  const proposedStock = selectedProduct
    ? mode === "INCREASE"
      ? selectedProduct.current_stock + Number(quantity || 0)
      : mode === "DECREASE"
        ? selectedProduct.current_stock - Number(quantity || 0)
        : Number(quantity || 0)
    : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Inventory"
        description="Monitor stock levels, low-stock alerts, and immutable movement history."
      />

      <div className="flex flex-wrap gap-2 border-b pb-3">
        {(
          [
            ["overview", "All Stock"],
            ["low_stock", "Low Stock"],
            ["out_of_stock", "Out of Stock"],
            ...(canMovements ? [["movements", "Movement Ledger"]] : []),
          ] as Array<[TabKey, string]>
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => {
              setTab(key);
              setPage(1);
            }}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              tab === key
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-slate-100",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "movements" ? (
        movementsQuery.isLoading ? (
          <TableSkeleton />
        ) : movementsQuery.isError ? (
          <ErrorState message={extractErrorMessage(movementsQuery.error)} />
        ) : !movementsQuery.data?.items.length ? (
          <EmptyState
            icon={Boxes}
            title="No inventory movements"
            description="Stock changes will appear here as an append-only ledger."
          />
        ) : (
          <DataTable
            columns={movementColumns}
            data={movementsQuery.data.items}
            keyExtractor={(m) => m.id}
            page={movementsQuery.data.page}
            totalPages={movementsQuery.data.total_pages}
            total={movementsQuery.data.total}
            onPageChange={setPage}
          />
        )
      ) : overviewQuery.isLoading ? (
        <TableSkeleton />
      ) : overviewQuery.isError ? (
        <ErrorState message={extractErrorMessage(overviewQuery.error)} />
      ) : !overviewQuery.data?.items.length ? (
        <EmptyState
          icon={Boxes}
          title="No items in this view"
          description="All active inventory levels look healthy."
        />
      ) : (
        <DataTable
          columns={overviewColumns}
          data={overviewQuery.data.items}
          keyExtractor={(i) => i.product_id}
          page={overviewQuery.data.page}
          totalPages={overviewQuery.data.total_pages}
          total={overviewQuery.data.total}
          onPageChange={setPage}
        />
      )}

      <Dialog
        open={adjustOpen}
        onClose={() => setAdjustOpen(false)}
        title={`Adjust Stock — ${selectedProduct?.name ?? ""}`}
        description={`Current stock: ${selectedProduct?.current_stock ?? 0} ${selectedProduct?.unit ?? ""}`}
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="adj_mode">Adjustment Mode</Label>
            <Select
              id="adj_mode"
              value={mode}
              onChange={(e) =>
                setMode(e.target.value as "INCREASE" | "DECREASE" | "SET")
              }
            >
              <option value="INCREASE">Increase (+)</option>
              <option value="DECREASE">Decrease (-)</option>
              <option value="SET">Set Target Quantity</option>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="adj_qty">Quantity</Label>
            <Input
              id="adj_qty"
              type="number"
              min={mode === "SET" ? 0 : 1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </div>
          <div className="rounded-md bg-slate-50 p-3 text-sm">
            Proposed stock:{" "}
            <strong
              className={cn(
                "tabular-nums",
                proposedStock < 0 ? "text-rose-600" : "text-foreground",
              )}
            >
              {proposedStock}
            </strong>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="adj_reason">Reason (Required)</Label>
            <Input
              id="adj_reason"
              placeholder="e.g., Cycle count correction"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>

          {!confirming ? (
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setAdjustOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={reason.trim().length < 2 || proposedStock < 0}
                onClick={() => setConfirming(true)}
              >
                Review Adjustment
              </Button>
            </div>
          ) : (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
              <p className="text-xs font-medium text-amber-900">
                Confirm stock change from {selectedProduct?.current_stock} to{" "}
                {proposedStock}? This creates an immutable ledger movement.
              </p>
              <div className="mt-3 flex justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setConfirming(false)}
                >
                  Back
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={adjustMutation.isPending}
                  onClick={() => adjustMutation.mutate()}
                >
                  {adjustMutation.isPending ? "Submitting..." : "Confirm Adjustment"}
                </Button>
              </div>
            </div>
          )}
        </div>
      </Dialog>
    </div>
  );
}
