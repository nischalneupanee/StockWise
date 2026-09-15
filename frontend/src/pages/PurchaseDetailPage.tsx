import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle, PackageCheck, Undo2, XCircle } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { purchasesApi } from "@/api/purchases";
import { supplierFinanceApi } from "@/api/supplierFinance";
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
  const canManageFinance = can("supplier_finance:manage");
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
  const [returnOpen, setReturnOpen] = useState(false);
  const [returnDate, setReturnDate] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [returnNotes, setReturnNotes] = useState("");
  const [returnQtys, setReturnQtys] = useState<Record<string, number>>({});
  const [returnIdemKey, setReturnIdemKey] = useState("");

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

  const financialQuery = useQuery({
    queryKey: ["purchases", purchaseId, "financial-summary"],
    queryFn: () => supplierFinanceApi.getPurchaseSummary(purchaseId!),
    enabled: Boolean(purchaseId) && canManageFinance,
  });

  const createReturnMutation = useMutation({
    mutationFn: async (completeNow: boolean) => {
      const items = Object.entries(returnQtys)
        .filter(([, q]) => q > 0)
        .map(([purchase_item_id, quantity]) => ({ purchase_item_id, quantity }));
      const draft = await supplierFinanceApi.createReturnDraft({
        purchase_id: purchaseId!,
        return_date: returnDate,
        notes: returnNotes || undefined,
        items,
      });
      if (completeNow) {
        return supplierFinanceApi.completeReturn(draft.id, returnIdemKey);
      }
      return draft;
    },
    onSuccess: (ret) => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      queryClient.invalidateQueries({ queryKey: ["supplier-returns"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      showSuccess(
        ret.status === "COMPLETED"
          ? `Supplier return ${ret.return_number} completed.`
          : `Saved draft return ${ret.return_number}.`,
      );
      setReturnOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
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
                {canManageFinance &&
                  (po.status === "PARTIALLY_RECEIVED" || po.status === "RECEIVED") && (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => {
                        setReturnQtys({});
                        setReturnNotes("");
                        setReturnDate(new Date().toISOString().slice(0, 10));
                        setReturnIdemKey(newIdempotencyKey());
                        setReturnOpen(true);
                      }}
                    >
                      <Undo2 className="h-4 w-4" />
                      Return to Supplier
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

      {financialQuery.data && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
            <div className="flex items-center gap-3">
              <CardTitle>Purchase Financial Summary</CardTitle>
              <StatusBadge status={financialQuery.data.financial_status} />
            </div>
            <Link
              to={`/suppliers/${po.supplier_id}`}
              className="text-xs font-medium text-blue-600 hover:underline"
            >
              Supplier Ledger & Payments
            </Link>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 sm:grid-cols-4">
              <div>
                <p className="text-xs text-muted-foreground">Received Value</p>
                <p className="mt-1 text-base font-semibold">
                  <CurrencyDisplay amount={financialQuery.data.received_purchase_value} />
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Accepted Credits</p>
                <p className="mt-1 text-base font-semibold text-emerald-700">
                  <CurrencyDisplay amount={financialQuery.data.accepted_supplier_credits} />
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Payments Allocated</p>
                <p className="mt-1 text-base font-semibold">
                  <CurrencyDisplay amount={financialQuery.data.payments_allocated} />
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Outstanding Payable</p>
                <p className="mt-1 text-base font-bold text-amber-700">
                  <CurrencyDisplay amount={financialQuery.data.outstanding_payable} />
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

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
      </Card>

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

      <Dialog
        open={returnOpen}
        onClose={() => setReturnOpen(false)}
        title={`Return Goods — ${po.purchase_number}`}
        description="Return received goods to supplier. Completing deducts inventory and creates a pending supplier credit."
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Return Date</Label>
              <Input
                type="date"
                value={returnDate}
                onChange={(e) => setReturnDate(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Notes</Label>
              <Input
                placeholder="Reason for supplier return"
                value={returnNotes}
                onChange={(e) => setReturnNotes(e.target.value)}
              />
            </div>
          </div>

          <div className="max-h-60 space-y-2 overflow-y-auto rounded-md border border-slate-200 p-2">
            {(financialQuery.data?.items ?? []).map((item) => (
              <div
                key={item.purchase_item_id}
                className="flex items-center justify-between gap-3 border-b border-slate-100 pb-2 last:border-b-0 last:pb-0 text-sm"
              >
                <div>
                  <div className="font-medium">{item.product_name_snapshot}</div>
                  <div className="text-xs text-muted-foreground">
                    {item.sku_snapshot} · Rec: {item.received_quantity} · Ret:{" "}
                    {item.returned_quantity} · Returnable: {item.returnable_quantity} (Stock:{" "}
                    {item.available_stock})
                  </div>
                </div>
                <Input
                  type="number"
                  min={0}
                  max={item.returnable_quantity}
                  className="w-24 text-right"
                  value={returnQtys[item.purchase_item_id] ?? 0}
                  onChange={(e) =>
                    setReturnQtys((prev) => ({
                      ...prev,
                      [item.purchase_item_id]: Math.max(0, Number(e.target.value) || 0),
                    }))
                  }
                />
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setReturnOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={
                Object.values(returnQtys).every((q) => q <= 0) ||
                createReturnMutation.isPending
              }
              onClick={() => createReturnMutation.mutate(false)}
            >
              Save Draft
            </Button>
            <Button
              type="button"
              disabled={
                Object.values(returnQtys).every((q) => q <= 0) ||
                createReturnMutation.isPending
              }
              onClick={() => createReturnMutation.mutate(true)}
            >
              Complete Return
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
