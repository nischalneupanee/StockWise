import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle, PackageCheck, XCircle } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { purchasesApi } from "@/api/purchases";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { DataTable } from "@/components/shared/DataTable";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/hooks/useAuth";

export function PurchaseDetailPage() {
  const { purchaseId } = useParams<{ purchaseId: string }>();
  const { can } = useAuth();
  const canManage = can("purchases:manage");
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [orderConfirmOpen, setOrderConfirmOpen] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [receiveOpen, setReceiveOpen] = useState(false);
  const [receiveDate, setReceiveDate] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [deliveryRef, setDeliveryRef] = useState("");
  const [receiveQtys, setReceiveQtys] = useState<Record<string, number>>({});
  const [receiveIdemKey, setReceiveIdemKey] = useState("");

  const poQuery = useQuery({
    queryKey: ["purchases", purchaseId],
    queryFn: () => purchasesApi.get(purchaseId!),
    enabled: Boolean(purchaseId),
  });

  const receiptsQuery = useQuery({
    queryKey: ["purchases", purchaseId, "receipts"],
    queryFn: () => purchasesApi.listReceipts(purchaseId!),
    enabled: Boolean(purchaseId),
  });

  const orderMutation = useMutation({
    mutationFn: () => purchasesApi.order(purchaseId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      showSuccess("Purchase order confirmed (ORDERED).");
      setOrderConfirmOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const cancelMutation = useMutation({
    mutationFn: () => purchasesApi.cancel(purchaseId!, cancelReason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      showSuccess("Purchase order cancelled.");
      setCancelOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const receiveMutation = useMutation({
    mutationFn: () => {
      const items = Object.entries(receiveQtys)
        .filter(([, qty]) => qty > 0)
        .map(([purchase_item_id, received_quantity]) => ({
          purchase_item_id,
          received_quantity,
        }));
      return purchasesApi.receive(
        purchaseId!,
        {
          received_date: receiveDate,
          supplier_delivery_ref: deliveryRef || undefined,
          items,
        },
        receiveIdemKey,
      );
    },
    onSuccess: (receipt) => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess(`Goods receipt ${receipt.receipt_number} recorded.`);
      setReceiveOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  if (poQuery.isLoading) return <TableSkeleton />;
  if (poQuery.isError)
    return <ErrorState message={extractErrorMessage(poQuery.error)} />;
  const po = poQuery.data;
  if (!po) return null;

  const openReceiveDialog = () => {
    const initial: Record<string, number> = {};
    for (const item of po.items) {
      initial[item.id] = item.outstanding_quantity;
    }
    setReceiveQtys(initial);
    setDeliveryRef("");
    setReceiveIdemKey(newIdempotencyKey());
    setReceiveOpen(true);
  };

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/purchases"
          className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Purchases
        </Link>
        <PageHeader
          title={`Purchase Order ${po.purchase_number}`}
          description={`Supplier: ${po.supplier_name ?? "—"} · Order Date: ${po.order_date}`}
          actions={
            canManage && (
              <>
                {po.status === "DRAFT" && (
                  <Button type="button" onClick={() => setOrderConfirmOpen(true)}>
                    <CheckCircle className="h-4 w-4" />
                    Confirm Order
                  </Button>
                )}
                {(po.status === "ORDERED" || po.status === "PARTIALLY_RECEIVED") && (
                  <Button type="button" onClick={openReceiveDialog}>
                    <PackageCheck className="h-4 w-4" />
                    Receive Goods
                  </Button>
                )}
                {(po.status === "DRAFT" ||
                  po.status === "ORDERED" ||
                  po.status === "PARTIALLY_RECEIVED") && (
                  <Button
                    type="button"
                    variant="destructive"
                    onClick={() => {
                      setCancelReason("");
                      setCancelOpen(true);
                    }}
                  >
                    <XCircle className="h-4 w-4" />
                    Cancel PO
                  </Button>
                )}
              </>
            )
          }
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Status</p>
            <div className="mt-1">
              <StatusBadge status={po.status} />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Subtotal</p>
            <p className="mt-1 text-lg font-semibold">
              <CurrencyDisplay amount={po.subtotal} />
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Tax / Discount</p>
            <p className="mt-1 text-sm">
              +<CurrencyDisplay amount={po.tax_amount} /> / -
              <CurrencyDisplay amount={po.discount_amount} />
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Grand Total</p>
            <p className="mt-1 text-lg font-bold">
              <CurrencyDisplay amount={po.grand_total} />
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Order Items</CardTitle>
        </CardHeader>
        <CardContent>
          <DataTable
            columns={[
              {
                header: "Product",
                accessor: (i) => (
                  <div>
                    <p className="font-medium">{i.product_name_snapshot}</p>
                    <p className="font-mono text-xs text-muted-foreground">
                      {i.sku_snapshot}
                    </p>
                  </div>
                ),
              },
              {
                header: "Ordered",
                className: "text-right tabular-nums",
                accessor: (i) => i.ordered_quantity,
              },
              {
                header: "Received",
                className: "text-right tabular-nums",
                accessor: (i) => i.received_quantity,
              },
              {
                header: "Remaining",
                className: "text-right tabular-nums font-semibold",
                accessor: (i) => i.outstanding_quantity,
              },
              {
                header: "Unit Cost",
                className: "text-right",
                accessor: (i) => <CurrencyDisplay amount={i.unit_cost} />,
              },
              {
                header: "Line Total",
                className: "text-right",
                accessor: (i) => <CurrencyDisplay amount={i.line_total} />,
              },
            ]}
            data={po.items}
            keyExtractor={(i) => i.id}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Goods Receipt History</CardTitle>
        </CardHeader>
        <CardContent>
          {receiptsQuery.isLoading ? (
            <TableSkeleton rows={2} />
          ) : !receiptsQuery.data?.length ? (
            <p className="text-sm text-muted-foreground">
              No goods receipts recorded yet.
            </p>
          ) : (
            <DataTable
              columns={[
                {
                  header: "Receipt #",
                  accessor: (r) => (
                    <span className="font-mono font-medium">{r.receipt_number}</span>
                  ),
                },
                {
                  header: "Received Date",
                  accessor: (r) => <DateDisplay value={r.received_date} />,
                },
                {
                  header: "Delivery Ref",
                  accessor: (r) => r.supplier_delivery_ref || "—",
                },
                {
                  header: "Total Value",
                  className: "text-right",
                  accessor: (r) => <CurrencyDisplay amount={r.total_received_value} />,
                },
              ]}
              data={receiptsQuery.data}
              keyExtractor={(r) => r.id}
            />
          )}
        </CardContent>
      </Dialog>

      <ConfirmDialog
        open={orderConfirmOpen}
        onClose={() => setOrderConfirmOpen(false)}
        onConfirm={() => orderMutation.mutate()}
        title="Confirm Purchase Order"
        description={`Confirm ${po.purchase_number} as ORDERED? Line quantities and costs will be locked.`}
        confirmLabel="Confirm Order"
        loading={orderMutation.isPending}
      />

      <Dialog
        open={receiveOpen}
        onClose={() => setReceiveOpen(false)}
        title={`Receive Goods — ${po.purchase_number}`}
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="rec_date">Received Date</Label>
              <Input
                id="rec_date"
                type="date"
                value={receiveDate}
                onChange={(e) => setReceiveDate(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="rec_ref">Supplier Delivery Ref (Optional)</Label>
              <Input
                id="rec_ref"
                value={deliveryRef}
                onChange={(e) => setDeliveryRef(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-2">
            {po.items
              .filter((i) => i.outstanding_quantity > 0)
              .map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between gap-4 rounded-md border p-3"
                >
                  <div>
                    <p className="text-sm font-medium">{item.product_name_snapshot}</p>
                    <p className="text-xs text-muted-foreground">
                      Ordered: {item.ordered_quantity} · Received:{" "}
                      {item.received_quantity} · Remaining:{" "}
                      {item.outstanding_quantity}
                    </p>
                  </div>
                  <Input
                    type="number"
                    min={0}
                    max={item.outstanding_quantity}
                    value={receiveQtys[item.id] ?? 0}
                    onChange={(e) =>
                      setReceiveQtys((prev) => ({
                        ...prev,
                        [item.id]: Math.min(
                          item.outstanding_quantity,
                          Math.max(0, Number(e.target.value)),
                        ),
                      }))
                    }
                    className="w-24 text-right"
                  />
                </div>
              ))}
          </div>

          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setReceiveOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={
                Object.values(receiveQtys).every((q) => q <= 0) ||
                receiveMutation.isPending
              }
              onClick={() => receiveMutation.mutate()}
            >
              {receiveMutation.isPending ? "Receiving..." : "Confirm Receipt"}
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={cancelOpen}
        onClose={() => setCancelOpen(false)}
        title={`Cancel ${po.purchase_number}`}
        description="Note: Cancelling a partially received purchase order prevents further receiving and preserves stock already received."
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="po_cancel_reason">Cancellation Reason</Label>
            <Input
              id="po_cancel_reason"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setCancelOpen(false)}
            >
              Back
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={cancelReason.trim().length < 2 || cancelMutation.isPending}
              onClick={() => cancelMutation.mutate()}
            >
              {cancelMutation.isPending ? "Cancelling..." : "Cancel Purchase"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
