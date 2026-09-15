import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Banknote,
  FileDown,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { salesApi } from "@/api/sales";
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
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import type { PaymentMethod } from "@/types";

export function SaleDetailPage() {
  const { saleId } = useParams<{ saleId: string }>();
  const { can } = useAuth();
  const canCancelReturn = can("sales:cancel_return");
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [payOpen, setPayOpen] = useState(false);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState<PaymentMethod>("cash");
  const [payIdemKey, setPayIdemKey] = useState("");

  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [refundOnCancel, setRefundOnCancel] = useState(false);
  const [cancelIdemKey, setCancelIdemKey] = useState("");

  const [returnOpen, setReturnOpen] = useState(false);
  const [returnReason, setReturnReason] = useState("");
  const [issueRefund, setIssueRefund] = useState(false);
  const [returnQtys, setReturnQtys] = useState<Record<string, number>>({});
  const [restockFlags, setRestockFlags] = useState<Record<string, boolean>>({});
  const [returnIdemKey, setReturnIdemKey] = useState("");

  const saleQuery = useQuery({
    queryKey: ["sales", saleId],
    queryFn: () => salesApi.get(saleId!),
    enabled: Boolean(saleId),
  });

  const paymentsQuery = useQuery({
    queryKey: ["sales", saleId, "payments"],
    queryFn: () => salesApi.listPayments(saleId!),
    enabled: Boolean(saleId),
  });

  const returnsQuery = useQuery({
    queryKey: ["sales", saleId, "returns"],
    queryFn: () => salesApi.listReturns(saleId!),
    enabled: Boolean(saleId) && canCancelReturn,
  });

  const refundsQuery = useQuery({
    queryKey: ["sales", saleId, "refunds"],
    queryFn: () => salesApi.listRefunds(saleId!),
    enabled: Boolean(saleId) && canCancelReturn,
  });

  const payMutation = useMutation({
    mutationFn: () =>
      salesApi.recordPayment(
        saleId!,
        { amount: payAmount, payment_method: payMethod },
        payIdemKey,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sales", saleId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess("Payment recorded.");
      setPayOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const cancelMutation = useMutation({
    mutationFn: () =>
      salesApi.cancel(
        saleId!,
        {
          reason: cancelReason,
          refund_collected_payments: refundOnCancel,
          refund_method: refundOnCancel ? "cash" : undefined,
        },
        cancelIdemKey,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sales"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess("Sale cancelled and inventory restored.");
      setCancelOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const returnMutation = useMutation({
    mutationFn: () => {
      const items = Object.entries(returnQtys)
        .filter(([, qty]) => qty > 0)
        .map(([sale_item_id, quantity_returned]) => ({
          sale_item_id,
          quantity_returned,
          restock_eligible: restockFlags[sale_item_id] ?? true,
        }));
      return salesApi.createReturn(
        saleId!,
        {
          reason: returnReason,
          issue_refund: issueRefund,
          refund_method: issueRefund ? "cash" : undefined,
          items,
        },
        returnIdemKey,
      );
    },
    onSuccess: (ret) => {
      queryClient.invalidateQueries({ queryKey: ["sales"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess(`Return ${ret.return_number} processed.`);
      setReturnOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const handleDownloadPdf = async () => {
    if (!saleQuery.data) return;
    try {
      const blob = await salesApi.downloadInvoicePdf(saleQuery.data.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${saleQuery.data.invoice_number ?? "invoice"}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(extractErrorMessage(err));
    }
  };

  if (saleQuery.isLoading) return <TableSkeleton />;
  if (saleQuery.isError)
    return <ErrorState message={extractErrorMessage(saleQuery.error)} />;
  const sale = saleQuery.data;
  if (!sale) return null;

  const canPay =
    sale.status !== "DRAFT" &&
    sale.status !== "CANCELLED" &&
    Number(sale.outstanding_balance) > 0;

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/sales"
          className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Sales
        </Link>
        <PageHeader
          title={`Invoice ${sale.invoice_number ?? "DRAFT"}`}
          description={`Customer: ${sale.customer_name ?? "Walk-in Customer"}`}
          actions={
            <>
              {sale.status !== "DRAFT" && (
                <Button type="button" variant="outline" onClick={handleDownloadPdf}>
                  <FileDown className="h-4 w-4" />
                  Download PDF
                </Button>
              )}
              {canPay && (
                <Button
                  type="button"
                  onClick={() => {
                    setPayAmount(sale.outstanding_balance);
                    setPayIdemKey(newIdempotencyKey());
                    setPayOpen(true);
                  }}
                >
                  <Banknote className="h-4 w-4" />
                  Record Payment
                </Button>
              )}
              {canCancelReturn &&
                (sale.status === "COMPLETED" ||
                  sale.status === "PARTIALLY_RETURNED") && (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      const q: Record<string, number> = {};
                      const r: Record<string, boolean> = {};
                      for (const item of sale.items) {
                        q[item.id] = 0;
                        r[item.id] = true;
                      }
                      setReturnQtys(q);
                      setRestockFlags(r);
                      setReturnReason("");
                      setIssueRefund(false);
                      setReturnIdemKey(newIdempotencyKey());
                      setReturnOpen(true);
                    }}
                  >
                    <RotateCcw className="h-4 w-4" />
                    Process Return
                  </Button>
                )}
              {canCancelReturn && sale.status === "COMPLETED" && (
                <Button
                  type="button"
                  variant="destructive"
                  onClick={() => {
                    setCancelReason("");
                    setRefundOnCancel(Number(sale.amount_paid) > 0);
                    setCancelIdemKey(newIdempotencyKey());
                    setCancelOpen(true);
                  }}
                >
                  <XCircle className="h-4 w-4" />
                  Cancel Sale
                </Button>
              )}
            </>
          }
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Status</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              <StatusBadge status={sale.status} />
              <StatusBadge status={sale.payment_status} />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Grand Total</p>
            <p className="mt-1 text-lg font-bold">
              <CurrencyDisplay amount={sale.grand_total} />
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Amount Paid / Refunded</p>
            <p className="mt-1 text-sm font-medium">
              <CurrencyDisplay amount={sale.amount_paid} /> /{" "}
              <CurrencyDisplay amount={sale.amount_refunded} />
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Outstanding Balance</p>
            <p className="mt-1 text-lg font-semibold">
              <CurrencyDisplay amount={sale.outstanding_balance} />
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Sale Items</CardTitle>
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
                header: "Qty",
                className: "text-right tabular-nums",
                accessor: (i) => i.quantity,
              },
              {
                header: "Unit Price",
                className: "text-right",
                accessor: (i) => <CurrencyDisplay amount={i.unit_price} />,
              },
              {
                header: "Discount",
                className: "text-right",
                accessor: (i) => <CurrencyDisplay amount={i.discount_amount} />,
              },
              {
                header: "Line Total",
                className: "text-right font-medium",
                accessor: (i) => <CurrencyDisplay amount={i.line_total} />,
              },
            ]}
            data={sale.items}
            keyExtractor={(i) => i.id}
          />
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Payment History</CardTitle>
          </CardHeader>
          <CardContent>
            {!paymentsQuery.data?.length ? (
              <p className="text-sm text-muted-foreground">No payments recorded.</p>
            ) : (
              <DataTable
                columns={[
                  {
                    header: "Date",
                    accessor: (p) => <DateDisplay value={p.paid_at} includeTime />,
                  },
                  { header: "Method", accessor: (p) => p.payment_method },
                  {
                    header: "Amount",
                    className: "text-right",
                    accessor: (p) => <CurrencyDisplay amount={p.amount} />,
                  },
                ]}
                data={paymentsQuery.data}
                keyExtractor={(p) => p.id}
              />
            )}
          </CardContent>
        </Card>

        {canCancelReturn && (
          <Card>
            <CardHeader>
              <CardTitle>Returns &amp; Refunds</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {!returnsQuery.data?.length ? (
                <p className="text-sm text-muted-foreground">No returns recorded.</p>
              ) : (
                <DataTable
                  columns={[
                    {
                      header: "Return #",
                      accessor: (r) => (
                        <span className="font-mono">{r.return_number}</span>
                      ),
                    },
                    {
                      header: "Date",
                      accessor: (r) => (
                        <DateDisplay value={r.processed_at} includeTime />
                      ),
                    },
                    {
                      header: "Refundable",
                      className: "text-right",
                      accessor: (r) => <CurrencyDisplay amount={r.refund_amount} />,
                    },
                  ]}
                  data={returnsQuery.data}
                  keyExtractor={(r) => r.id}
                />
              )}
              {refundsQuery.data && refundsQuery.data.length > 0 && (
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase text-muted-foreground">
                    Recorded Refunds
                  </p>
                  <DataTable
                    columns={[
                      {
                        header: "Date",
                        accessor: (r) => (
                          <DateDisplay value={r.refunded_at} includeTime />
                        ),
                      },
                      { header: "Method", accessor: (r) => r.refund_method },
                      {
                        header: "Amount",
                        className: "text-right",
                        accessor: (r) => <CurrencyDisplay amount={r.amount} />,
                      },
                    ]}
                    data={refundsQuery.data}
                    keyExtractor={(r) => r.id}
                  />
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      {/* Record Payment Dialog */}
      <Dialog
        open={payOpen}
        onClose={() => setPayOpen(false)}
        title="Record Payment"
        description={`Outstanding balance: ${sale.outstanding_balance}`}
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="pay_amt">Amount</Label>
            <Input
              id="pay_amt"
              value={payAmount}
              onChange={(e) => setPayAmount(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pay_method">Payment Method</Label>
            <Select
              id="pay_method"
              value={payMethod}
              onChange={(e) => setPayMethod(e.target.value as PaymentMethod)}
            >
              <option value="cash">Cash</option>
              <option value="card">Card</option>
              <option value="bank_transfer">Bank Transfer</option>
              <option value="mobile_wallet">Mobile Wallet</option>
              <option value="other">Other</option>
            </Select>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setPayOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={Number(payAmount) <= 0 || payMutation.isPending}
              onClick={() => payMutation.mutate()}
            >
              {payMutation.isPending ? "Recording..." : "Record Payment"}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Cancel Sale Dialog */}
      <Dialog
        open={cancelOpen}
        onClose={() => setCancelOpen(false)}
        title="Cancel Completed Sale"
        description="This reverses inventory deductions via SALE_REVERSAL movements."
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="sale_cancel_reason">Cancellation Reason</Label>
            <Input
              id="sale_cancel_reason"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </div>
          {Number(sale.amount_paid) > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={refundOnCancel}
                onChange={(e) => setRefundOnCancel(e.target.checked)}
              />
              Record cash refund for collected payment ({sale.amount_paid})
            </label>
          )}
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
              {cancelMutation.isPending ? "Cancelling..." : "Confirm Cancellation"}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Return Dialog */}
      <Dialog
        open={returnOpen}
        onClose={() => setReturnOpen(false)}
        title="Process Customer Return"
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ret_reason">Return Reason</Label>
            <Input
              id="ret_reason"
              value={returnReason}
              onChange={(e) => setReturnReason(e.target.value)}
            />
          </div>
          <div className="space-y-2">
            {sale.items.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3"
              >
                <div>
                  <p className="text-sm font-medium">{item.product_name_snapshot}</p>
                  <p className="text-xs text-muted-foreground">
                    Sold: {item.quantity}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <label className="flex items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      checked={restockFlags[item.id] ?? true}
                      onChange={(e) =>
                        setRestockFlags((prev) => ({
                          ...prev,
                          [item.id]: e.target.checked,
                        }))
                      }
                    />
                    Restock eligible
                  </label>
                  <Input
                    type="number"
                    min={0}
                    max={item.quantity}
                    value={returnQtys[item.id] ?? 0}
                    onChange={(e) =>
                      setReturnQtys((prev) => ({
                        ...prev,
                        [item.id]: Math.min(
                          item.quantity,
                          Math.max(0, Number(e.target.value)),
                        ),
                      }))
                    }
                    className="w-20 text-right"
                  />
                </div>
              </div>
            ))}
          </div>
          {Number(sale.amount_paid) > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={issueRefund}
                onChange={(e) => setIssueRefund(e.target.checked)}
              />
              Issue immediate cash refund for returned value
            </label>
          )}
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
              disabled={
                returnReason.trim().length < 2 ||
                Object.values(returnQtys).every((q) => q <= 0) ||
                returnMutation.isPending
              }
              onClick={() => returnMutation.mutate()}
            >
              {returnMutation.isPending ? "Processing..." : "Confirm Return"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
