import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  Download,
  FileText,
  RotateCcw,
  Undo2,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { purchasesApi } from "@/api/purchases";
import { supplierFinanceApi } from "@/api/supplierFinance";
import { suppliersApi } from "@/api/suppliers";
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
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import { formatCurrency } from "@/utils/format";
import type {
  PurchaseFinancialSummary,
  PurchaseListItem,
  SupplierPayment,
  SupplierPaymentMethod,
  SupplierReturn,
  SupplierStatementEntry,
} from "@/types";

type TabKey = "purchases" | "payments" | "returns" | "statement";

export function SupplierDetailPage() {
  const { supplierId } = useParams<{ supplierId: string }>();
  const { can } = useAuth();
  const { currencyCode, currencySymbol } = useBusinessSettings();
  const canManageFinance = can("supplier_finance:manage");
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [tab, setTab] = useState<TabKey>("purchases");
  const [stmtStart, setStmtStart] = useState("");
  const [stmtEnd, setStmtEnd] = useState("");
  const [stmtPage, setStmtPage] = useState(1);
  const [exportingFormat, setExportingFormat] = useState<"csv" | "pdf" | null>(
    null,
  );

  // Record payment modal state
  const [payOpen, setPayOpen] = useState(false);
  const [payDate, setPayDate] = useState(new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] =
    useState<SupplierPaymentMethod>("bank_transfer");
  const [payRef, setPayRef] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [allocInputs, setAllocInputs] = useState<Record<string, string>>({});
  const [payIdemKey, setPayIdemKey] = useState("");

  // Reverse payment modal state
  const [reverseTarget, setReverseTarget] = useState<SupplierPayment | null>(
    null,
  );
  const [reverseReason, setReverseReason] = useState("");
  const [reverseIdemKey, setReverseIdemKey] = useState("");

  // Credit decision modal state
  const [creditTarget, setCreditTarget] = useState<SupplierReturn | null>(null);
  const [creditDecision, setCreditDecision] = useState<
    "CONFIRMED" | "PARTIALLY_ACCEPTED" | "REJECTED"
  >("CONFIRMED");
  const [acceptedAmount, setAcceptedAmount] = useState("");
  const [creditReason, setCreditReason] = useState("");

  const supplierQuery = useQuery({
    queryKey: ["suppliers", supplierId],
    queryFn: () => suppliersApi.get(supplierId!),
    enabled: Boolean(supplierId),
  });

  const summaryQuery = useQuery({
    queryKey: ["suppliers", supplierId, "financial-summary"],
    queryFn: () => supplierFinanceApi.getSupplierSummary(supplierId!),
    enabled: Boolean(supplierId) && canManageFinance,
  });

  const purchasesQuery = useQuery({
    queryKey: ["suppliers", supplierId, "purchases"],
    queryFn: () =>
      purchasesApi.supplierHistory(supplierId!, { page: 1, page_size: 50 }),
    enabled: Boolean(supplierId),
  });

  const eligiblePayableQueries = useQuery({
    queryKey: [
      "suppliers",
      supplierId,
      "payable-purchases",
      purchasesQuery.data?.items.map((p) => p.id).join(","),
    ],
    queryFn: async () => {
      const received = (purchasesQuery.data?.items ?? []).filter(
        (p) => p.status === "PARTIALLY_RECEIVED" || p.status === "RECEIVED",
      );
      const summaries = await Promise.all(
        received.map((p) => supplierFinanceApi.getPurchaseSummary(p.id)),
      );
      return summaries.filter((s) => Number(s.outstanding_payable) > 0);
    },
    enabled: Boolean(purchasesQuery.data) && payOpen && canManageFinance,
  });

  const paymentsQuery = useQuery({
    queryKey: ["supplier-payments", supplierId],
    queryFn: () =>
      supplierFinanceApi.listPayments({ supplier_id: supplierId, page_size: 50 }),
    enabled: Boolean(supplierId) && canManageFinance,
  });

  const returnsQuery = useQuery({
    queryKey: ["supplier-returns", supplierId],
    queryFn: () =>
      supplierFinanceApi.listReturns({ supplier_id: supplierId, page_size: 50 }),
    enabled: Boolean(supplierId) && canManageFinance,
  });

  const statementQuery = useQuery({
    queryKey: ["suppliers", supplierId, "statement", stmtStart, stmtEnd, stmtPage],
    queryFn: () =>
      supplierFinanceApi.getSupplierStatement(supplierId!, {
        start_date: stmtStart || undefined,
        end_date: stmtEnd || undefined,
        page: stmtPage,
        page_size: 20,
      }),
    enabled: Boolean(supplierId) && canManageFinance && tab === "statement",
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["suppliers"] });
    queryClient.invalidateQueries({ queryKey: ["supplier-payments"] });
    queryClient.invalidateQueries({ queryKey: ["supplier-returns"] });
    queryClient.invalidateQueries({ queryKey: ["purchases"] });
  };

  const totalAllocated = useMemo(() => {
    return Object.values(allocInputs).reduce((sum, raw) => {
      const n = Number(raw);
      return sum + (Number.isFinite(n) && n > 0 ? n : 0);
    }, 0);
  }, [allocInputs]);

  const payMutation = useMutation({
    mutationFn: () => {
      const allocations = Object.entries(allocInputs)
        .filter(([, v]) => Number(v) > 0)
        .map(([purchase_id, v]) => ({
          purchase_id,
          allocated_amount: Number(v).toFixed(2),
        }));
      return supplierFinanceApi.createPayment(
        {
          supplier_id: supplierId!,
          payment_date: payDate,
          amount: totalAllocated.toFixed(2),
          payment_method: payMethod,
          reference_number: payRef || undefined,
          notes: payNotes || undefined,
          allocations,
        },
        payIdemKey,
      );
    },
    onSuccess: (created) => {
      invalidateAll();
      showSuccess(`Recorded supplier payment ${created.payment_number}.`);
      setPayOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const reverseMutation = useMutation({
    mutationFn: () =>
      supplierFinanceApi.reversePayment(
        reverseTarget!.id,
        reverseReason,
        reverseIdemKey,
      ),
    onSuccess: () => {
      invalidateAll();
      showSuccess("Supplier payment reversed.");
      setReverseTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const completeReturnMutation = useMutation({
    mutationFn: (retId: string) =>
      supplierFinanceApi.completeReturn(retId, newIdempotencyKey()),
    onSuccess: () => {
      invalidateAll();
      showSuccess("Supplier return completed and inventory deducted.");
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const creditDecisionMutation = useMutation({
    mutationFn: () =>
      supplierFinanceApi.decideCredit(creditTarget!.id, {
        decision: creditDecision,
        accepted_credit_amount:
          creditDecision === "PARTIALLY_ACCEPTED" ? acceptedAmount : undefined,
        reason: creditReason || undefined,
      }),
    onSuccess: () => {
      invalidateAll();
      showSuccess("Supplier credit decision recorded.");
      setCreditTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const handleExportStatement = async (format: "csv" | "pdf") => {
    if (!supplierId) return;
    setExportingFormat(format);
    try {
      const blob = await supplierFinanceApi.exportStatement(supplierId, format, {
        start_date: stmtStart || undefined,
        end_date: stmtEnd || undefined,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `supplier-statement-${supplierId}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showSuccess(`Statement exported (${format.toUpperCase()}).`);
    } catch (err) {
      showError(extractErrorMessage(err));
    } finally {
      setExportingFormat(null);
    }
  };

  if (supplierQuery.isLoading) return <TableSkeleton rows={6} />;
  if (supplierQuery.isError || !supplierQuery.data) {
    return (
      <ErrorState
        message={extractErrorMessage(supplierQuery.error)}
        onRetry={() => supplierQuery.refetch()}
      />
    );
  }

  const supplier = supplierQuery.data;
  const summary = summaryQuery.data;

  const purchaseCols: Column<PurchaseListItem>[] = [
    {
      header: "PO Number",
      accessor: (p) => (
        <Link
          to={`/purchases/${p.id}`}
          className="font-mono font-medium text-blue-600 hover:underline"
        >
          {p.purchase_number}
        </Link>
      ),
    },
    { header: "Order Date", accessor: (p) => <DateDisplay value={p.order_date} /> },
    { header: "Status", accessor: (p) => <StatusBadge status={p.status} /> },
    {
      header: "Grand Total",
      className: "text-right",
      accessor: (p) => <CurrencyDisplay amount={p.grand_total} />,
    },
  ];

  const paymentCols: Column<SupplierPayment>[] = [
    {
      header: "Payment #",
      accessor: (p) => (
        <span className="font-mono font-medium">{p.payment_number}</span>
      ),
    },
    { header: "Date", accessor: (p) => <DateDisplay value={p.payment_date} /> },
    { header: "Method", accessor: (p) => p.payment_method.replace("_", " ") },
    {
      header: "Allocations",
      accessor: (p) => (
        <div className="space-y-0.5 text-xs">
          {p.allocations.map((a) => (
            <div key={a.id}>
              <Link
                to={`/purchases/${a.purchase_id}`}
                className="font-mono text-blue-600 hover:underline"
              >
                {a.purchase_number ?? a.purchase_id.slice(0, 8)}
              </Link>
              {": "}
              <CurrencyDisplay amount={a.allocated_amount} />
            </div>
          ))}
        </div>
      ),
    },
    {
      header: "Amount",
      className: "text-right",
      accessor: (p) => <CurrencyDisplay amount={p.amount} />,
    },
    { header: "Status", accessor: (p) => <StatusBadge status={p.status} /> },
    {
      header: "Actions",
      className: "text-right",
      accessor: (p) =>
        p.status === "POSTED" ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setReverseTarget(p);
              setReverseReason("");
              setReverseIdemKey(newIdempotencyKey());
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reverse
          </Button>
        ) : (
          <span className="text-xs text-slate-500">Reversed</span>
        ),
    },
  ];

  const returnCols: Column<SupplierReturn>[] = [
    {
      header: "Return #",
      accessor: (r) => (
        <span className="font-mono font-medium">{r.return_number}</span>
      ),
    },
    {
      header: "Purchase",
      accessor: (r) => (
        <Link
          to={`/purchases/${r.purchase_id}`}
          className="font-mono text-blue-600 hover:underline"
        >
          {r.purchase_number ?? r.purchase_id.slice(0, 8)}
        </Link>
      ),
    },
    { header: "Date", accessor: (r) => <DateDisplay value={r.return_date} /> },
    { header: "Status", accessor: (r) => <StatusBadge status={r.status} /> },
    {
      header: "Credit Status",
      accessor: (r) => <StatusBadge status={r.credit_status} />,
    },
    {
      header: "Expected / Accepted",
      className: "text-right",
      accessor: (r) => (
        <div className="text-right text-xs">
          <div>
            Exp: <CurrencyDisplay amount={r.expected_credit_amount} />
          </div>
          <div className="text-emerald-700">
            Acc: <CurrencyDisplay amount={r.accepted_credit_amount} />
          </div>
        </div>
      ),
    },
    {
      header: "Actions",
      className: "text-right",
      accessor: (r) => (
        <div className="flex justify-end gap-2">
          {r.status === "DRAFT" && (
            <Button
              type="button"
              size="sm"
              onClick={() => completeReturnMutation.mutate(r.id)}
              disabled={completeReturnMutation.isPending}
            >
              Complete Return
            </Button>
          )}
          {r.status === "COMPLETED" &&
            r.credit_status === "PENDING_CONFIRMATION" && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setCreditTarget(r);
                  setCreditDecision("CONFIRMED");
                  setAcceptedAmount(r.expected_credit_amount);
                  setCreditReason("");
                }}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                Credit Decision
              </Button>
            )}
        </div>
      ),
    },
  ];

  const statementCols: Column<SupplierStatementEntry>[] = [
    { header: "Date", accessor: (e) => <DateDisplay value={e.entry_date} /> },
    {
      header: "Reference",
      accessor: (e) => (
        <span className="font-mono text-xs">{e.reference_number}</span>
      ),
    },
    {
      header: "Type",
      accessor: (e) => <StatusBadge status={e.entry_type} />,
    },
    { header: "Description", accessor: (e) => e.description },
    {
      header: "Increase",
      className: "text-right",
      accessor: (e) =>
        e.direction === "INCREASE" ? (
          <CurrencyDisplay amount={e.amount} />
        ) : (
          "—"
        ),
    },
    {
      header: "Decrease",
      className: "text-right",
      accessor: (e) =>
        e.direction === "DECREASE" ? (
          <CurrencyDisplay amount={e.amount} />
        ) : (
          "—"
        ),
    },
    {
      header: "Balance",
      className: "text-right font-semibold",
      accessor: (e) => <CurrencyDisplay amount={e.running_balance} />,
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={supplier.name}
        description={
          [supplier.contact_person, supplier.email, supplier.phone]
            .filter(Boolean)
            .join(" · ") || "Supplier profile and financial ledger."
        }
        actions={
          <div className="flex flex-wrap gap-2">
            <Link to="/suppliers">
              <Button type="button" variant="outline">
                <ArrowLeft className="h-4 w-4" />
                Suppliers
              </Button>
            </Link>
            {canManageFinance && (
              <Button
                type="button"
                onClick={() => {
                  setAllocInputs({});
                  setPayRef("");
                  setPayNotes("");
                  setPayDate(new Date().toISOString().slice(0, 10));
                  setPayIdemKey(newIdempotencyKey());
                  setPayOpen(true);
                }}
              >
                <CreditCard className="h-4 w-4" />
                Record Payment
              </Button>
            )}
          </div>
        }
      />

      {summary && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            title="Received Purchase Value"
            value={formatCurrency(
              summary.gross_received_purchase_value,
              currencyCode,
              currencySymbol,
            )}
            icon={FileText}
          />
          <StatCard
            title="Accepted Supplier Credits"
            value={formatCurrency(
              summary.accepted_supplier_credits,
              currencyCode,
              currencySymbol,
            )}
            subtitle={
              Number(summary.pending_expected_credits) > 0
                ? `Pending credit: ${formatCurrency(summary.pending_expected_credits, currencyCode, currencySymbol)}`
                : undefined
            }
            icon={Undo2}
          />
          <StatCard
            title="Total Payments"
            value={formatCurrency(
              summary.payments_made,
              currencyCode,
              currencySymbol,
            )}
            icon={CreditCard}
          />
          <StatCard
            title="Outstanding Payable"
            value={formatCurrency(
              summary.outstanding_payable,
              currencyCode,
              currencySymbol,
            )}
            icon={CreditCard}
          />
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {(
          [
            ["purchases", "Purchase History"],
            ["payments", "Payments"],
            ["returns", "Supplier Returns"],
            ["statement", "Financial Statement"],
          ] as Array<[TabKey, string]>
        ).map(([key, label]) => (
          <Button
            key={key}
            type="button"
            variant={tab === key ? "default" : "ghost"}
            size="sm"
            onClick={() => setTab(key)}
          >
            {label}
          </Button>
        ))}
      </div>

      {tab === "purchases" &&
        ((purchasesQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No purchases yet"
            description="No purchase orders recorded for this supplier."
          />
        ) : (
          <DataTable
            columns={purchaseCols}
            data={purchasesQuery.data?.items ?? []}
            keyExtractor={(p) => p.id}
          />
        ))}

      {tab === "payments" &&
        ((paymentsQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No supplier payments"
            description="Record a payment against received purchases to track settlements."
          />
        ) : (
          <DataTable
            columns={paymentCols}
            data={paymentsQuery.data?.items ?? []}
            keyExtractor={(p) => p.id}
          />
        ))}

      {tab === "returns" &&
        ((returnsQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No supplier returns"
            description="Create a return from any received Purchase Detail page."
          />
        ) : (
          <DataTable
            columns={returnCols}
            data={returnsQuery.data?.items ?? []}
            keyExtractor={(r) => r.id}
          />
        ))}

      {tab === "statement" && (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 pt-4">
              <div className="space-y-1">
                <Label>Start Date</Label>
                <Input
                  type="date"
                  value={stmtStart}
                  onChange={(e) => {
                    setStmtStart(e.target.value);
                    setStmtPage(1);
                  }}
                />
              </div>
              <div className="space-y-1">
                <Label>End Date</Label>
                <Input
                  type="date"
                  value={stmtEnd}
                  onChange={(e) => {
                    setStmtEnd(e.target.value);
                    setStmtPage(1);
                  }}
                />
              </div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={exportingFormat !== null}
                  onClick={() => handleExportStatement("csv")}
                >
                  <Download className="h-3.5 w-3.5" />
                  {exportingFormat === "csv" ? "Exporting..." : "Export CSV"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={exportingFormat !== null}
                  onClick={() => handleExportStatement("pdf")}
                >
                  <Download className="h-3.5 w-3.5" />
                  {exportingFormat === "pdf" ? "Exporting..." : "Export PDF"}
                </Button>
              </div>
              {statementQuery.data && (
                <div className="ml-auto flex gap-6 text-sm">
                  <div>
                    Opening:{" "}
                    <span className="font-semibold">
                      <CurrencyDisplay amount={statementQuery.data.opening_balance} />
                    </span>
                  </div>
                  <div>
                    Closing:{" "}
                    <span className="font-semibold">
                      <CurrencyDisplay amount={statementQuery.data.closing_balance} />
                    </span>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {(statementQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="No ledger entries"
              description="No financial activity found for the selected date range."
            />
          ) : (
            <DataTable
              columns={statementCols}
              data={statementQuery.data?.items ?? []}
              keyExtractor={(e) => `${e.entry_type}-${e.reference_id}-${e.created_at}`}
              page={stmtPage}
              totalPages={statementQuery.data?.total_pages ?? 1}
              onPageChange={setStmtPage}
            />
          )}
        </div>
      )}

      {/* Record Supplier Payment Dialog */}
      <Dialog
        open={payOpen}
        onClose={() => setPayOpen(false)}
        title="Record Supplier Payment"
        description="Allocate payment across received purchase orders with outstanding balances."
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Payment Date</Label>
              <Input
                type="date"
                value={payDate}
                onChange={(e) => setPayDate(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Method</Label>
              <Select
                value={payMethod}
                onChange={(e) =>
                  setPayMethod(e.target.value as SupplierPaymentMethod)
                }
              >
                <option value="bank_transfer">Bank Transfer</option>
                <option value="cash">Cash</option>
                <option value="cheque">Cheque</option>
                <option value="card">Card</option>
                <option value="mobile_wallet">Mobile Wallet</option>
                <option value="other">Other</option>
              </Select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Reference #</Label>
              <Input
                placeholder="Cheque / Bank TXN ID"
                value={payRef}
                onChange={(e) => setPayRef(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Notes</Label>
              <Input
                placeholder="Optional notes"
                value={payNotes}
                onChange={(e) => setPayNotes(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-2">
            <Label>Purchase Allocations</Label>
            {eligiblePayableQueries.isLoading ? (
              <p className="text-xs text-slate-500">Loading payable purchases...</p>
            ) : (eligiblePayableQueries.data?.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-500">
                No received purchases have an outstanding payable balance.
              </p>
            ) : (
              <div className="max-h-52 space-y-2 overflow-y-auto rounded-md border border-slate-200 p-2">
                {eligiblePayableQueries.data!.map((po: PurchaseFinancialSummary) => (
                  <div
                    key={po.purchase_id}
                    className="flex items-center justify-between gap-3 text-sm"
                  >
                    <div>
                      <div className="font-mono font-medium">
                        {po.purchase_number}
                      </div>
                      <div className="text-xs text-slate-500">
                        Due: <CurrencyDisplay amount={po.outstanding_payable} />
                      </div>
                    </div>
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      max={po.outstanding_payable}
                      className="w-32 text-right"
                      placeholder="0.00"
                      value={allocInputs[po.purchase_id] ?? ""}
                      onChange={(e) =>
                        setAllocInputs((prev) => ({
                          ...prev,
                          [po.purchase_id]: e.target.value,
                        }))
                      }
                    />
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-sm font-medium">
            <span>Total Payment Amount</span>
            <CurrencyDisplay amount={totalAllocated.toFixed(2)} />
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
              disabled={totalAllocated <= 0 || payMutation.isPending}
              onClick={() => payMutation.mutate()}
            >
              {payMutation.isPending ? "Recording..." : "Confirm Payment"}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Reverse Payment Dialog */}
      <Dialog
        open={Boolean(reverseTarget)}
        onClose={() => setReverseTarget(null)}
        title={`Reverse ${reverseTarget?.payment_number ?? "Payment"}`}
        description="Reversing a payment preserves audit history and restores outstanding purchase balances."
      >
        <div className="space-y-4">
          <div className="space-y-1">
            <Label>Reversal Reason *</Label>
            <Input
              placeholder="e.g., Cheque bounced / Duplicate entry"
              value={reverseReason}
              onChange={(e) => setReverseReason(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setReverseTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={reverseReason.trim().length < 2 || reverseMutation.isPending}
              onClick={() => reverseMutation.mutate()}
            >
              Confirm Reversal
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Credit Decision Dialog */}
      <Dialog
        open={Boolean(creditTarget)}
        onClose={() => setCreditTarget(null)}
        title={`Supplier Credit Decision (${creditTarget?.return_number ?? ""})`}
        description={`Expected credit: ${creditTarget?.expected_credit_amount ?? "0.00"}`}
      >
        <div className="space-y-4">
          <div className="space-y-1">
            <Label>Decision</Label>
            <Select
              value={creditDecision}
              onChange={(e) =>
                setCreditDecision(
                  e.target.value as
                    | "CONFIRMED"
                    | "PARTIALLY_ACCEPTED"
                    | "REJECTED",
                )
              }
            >
              <option value="CONFIRMED">Confirm Full Credit</option>
              <option value="PARTIALLY_ACCEPTED">Partially Accept Credit</option>
              <option value="REJECTED">Reject Credit</option>
            </Select>
          </div>

          {creditDecision === "PARTIALLY_ACCEPTED" && (
            <div className="space-y-1">
              <Label>Accepted Credit Amount *</Label>
              <Input
                type="number"
                step="0.01"
                value={acceptedAmount}
                onChange={(e) => setAcceptedAmount(e.target.value)}
              />
            </div>
          )}

          <div className="space-y-1">
            <Label>
              Reason {creditDecision !== "CONFIRMED" ? "*" : "(Optional)"}
            </Label>
            <Input
              placeholder="Supplier credit note reference or adjustment reason"
              value={creditReason}
              onChange={(e) => setCreditReason(e.target.value)}
            />
          </div>

          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setCreditTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={creditDecisionMutation.isPending}
              onClick={() => creditDecisionMutation.mutate()}
            >
              Save Decision
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
