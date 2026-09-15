import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Boxes,
  Download,
  HelpCircle,
  PackageX,
  Settings2,
  ShoppingBag,
  TrendingUp,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { categoriesApi } from "@/api/categories";
import { extractErrorMessage } from "@/api/client";
import { inventoryPlanningApi } from "@/api/inventoryPlanning";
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
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import type {
  AbcAnalysisItem,
  AbcClass,
  InventoryHealthStatus,
  ReplenishmentRecommendationItem,
  SlowMovingClass,
  SlowMovingItem,
} from "@/types";

type PlanningTab = "recommendations" | "analytics" | "slow_moving";

export function InventoryPlanningPage() {
  const { can } = useAuth();
  const canManage = can("inventory_planning:manage");
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [tab, setTab] = useState<PlanningTab>("recommendations");
  const [periodDays, setPeriodDays] = useState(30);
  const [search, setSearch] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [healthFilter, setHealthFilter] = useState<string>("");
  const [abcFilter, setAbcFilter] = useState<string>("");
  const [slowClass, setSlowClass] = useState<string>("");
  const [page, setPage] = useState(1);

  const [selectedMap, setSelectedMap] = useState<
    Record<string, { item: ReplenishmentRecommendationItem; qty: number; supplierId: string }>
  >({});
  const [draftModalOpen, setDraftModalOpen] = useState(false);
  const [draftNotes, setDraftNotes] = useState("");
  const [explainProductId, setExplainProductId] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [leadTimeInput, setLeadTimeInput] = useState("7");
  const [reviewDaysInput, setReviewDaysInput] = useState("14");
  const [safetyDaysInput, setSafetyDaysInput] = useState("3");
  const [slowDaysInput, setSlowDaysInput] = useState("30");
  const [exporting, setExporting] = useState(false);

  const overviewQuery = useQuery({
    queryKey: ["inventory-planning", "overview", periodDays],
    queryFn: () => inventoryPlanningApi.overview(periodDays),
  });

  const recsQuery = useQuery({
    queryKey: [
      "inventory-planning",
      "recommendations",
      periodDays,
      search,
      categoryId,
      supplierId,
      healthFilter,
      abcFilter,
      page,
    ],
    queryFn: () =>
      inventoryPlanningApi.recommendations({
        period_days: periodDays,
        search: search || undefined,
        category_id: categoryId || undefined,
        supplier_id: supplierId || undefined,
        health_status: (healthFilter || undefined) as InventoryHealthStatus | undefined,
        abc_class: (abcFilter || undefined) as AbcClass | undefined,
        page,
        page_size: 20,
      }),
    enabled: tab === "recommendations",
  });

  const demandQuery = useQuery({
    queryKey: ["inventory-planning", "demand", periodDays],
    queryFn: () => inventoryPlanningApi.demandAnalysis(periodDays),
    enabled: tab === "analytics",
  });

  const abcQuery = useQuery({
    queryKey: ["inventory-planning", "abc", periodDays, abcFilter, search, page],
    queryFn: () =>
      inventoryPlanningApi.abcAnalysis({
        period_days: periodDays,
        abc_class: (abcFilter || undefined) as AbcClass | undefined,
        search: search || undefined,
        page,
        page_size: 20,
      }),
    enabled: tab === "analytics",
  });

  const slowQuery = useQuery({
    queryKey: ["inventory-planning", "slow-moving", periodDays, slowClass, search, page],
    queryFn: () =>
      inventoryPlanningApi.slowMoving({
        period_days: periodDays,
        classification: (slowClass || undefined) as SlowMovingClass | undefined,
        search: search || undefined,
        page,
        page_size: 20,
      }),
    enabled: tab === "slow_moving",
  });

  const explainQuery = useQuery({
    queryKey: ["inventory-planning", "explain", explainProductId, periodDays],
    queryFn: () => inventoryPlanningApi.explanation(explainProductId!, periodDays),
    enabled: Boolean(explainProductId),
  });

  const categoriesQuery = useQuery({
    queryKey: ["categories", "all"],
    queryFn: () => categoriesApi.list({ page_size: 100 }),
  });

  const suppliersQuery = useQuery({
    queryKey: ["suppliers", "all"],
    queryFn: () => suppliersApi.list({ page_size: 100 }),
  });

  const updateSettingsMutation = useMutation({
    mutationFn: () =>
      inventoryPlanningApi.updateSettings({
        default_lead_time_days: Number(leadTimeInput),
        review_period_days: Number(reviewDaysInput),
        safety_stock_days: Number(safetyDaysInput),
        slow_moving_days: Number(slowDaysInput),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory-planning"] });
      showSuccess("Inventory planning defaults updated.");
      setSettingsOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const draftPoMutation = useMutation({
    mutationFn: () =>
      inventoryPlanningApi.createDraftPurchases({
        notes: draftNotes || undefined,
        items: Object.values(selectedMap).map((entry) => ({
          product_id: entry.item.product_id,
          quantity: entry.qty,
          supplier_id: entry.supplierId || undefined,
        })),
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["purchases"] });
      showSuccess(
        `Created ${res.created_purchases.length} draft purchase order(s): ${res.created_purchases.map((p) => p.purchase_number).join(", ")}.`,
      );
      setSelectedMap({});
      setDraftModalOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const selectedCount = Object.keys(selectedMap).length;
  const missingSupplierCount = useMemo(
    () => Object.values(selectedMap).filter((e) => !e.supplierId).length,
    [selectedMap],
  );

  const toggleSelection = (item: ReplenishmentRecommendationItem) => {
    setSelectedMap((prev) => {
      const next = { ...prev };
      if (next[item.product_id]) {
        delete next[item.product_id];
      } else {
        next[item.product_id] = {
          item,
          qty: item.suggested_quantity > 0 ? item.suggested_quantity : 1,
          supplierId: item.supplier_id ?? "",
        };
      }
      return next;
    });
  };

  const handleExport = async () => {
    const report =
      tab === "analytics"
        ? "abc"
        : tab === "slow_moving"
          ? "slow_moving"
          : "recommendations";
    setExporting(true);
    try {
      const blob = await inventoryPlanningApi.exportCsv(report, {
        period_days: periodDays,
        search: search || undefined,
        category_id: categoryId || undefined,
        supplier_id: supplierId || undefined,
        health_status: healthFilter || undefined,
        abc_class: abcFilter || undefined,
        classification: slowClass || undefined,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `inventory-${report}-${periodDays}d.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showSuccess("Inventory planning CSV exported.");
    } catch (err) {
      showError(extractErrorMessage(err));
    } finally {
      setExporting(false);
    }
  };

  const recColumns: Column<ReplenishmentRecommendationItem>[] = [
    {
      header: "Select",
      accessor: (r) => (
        <input
          type="checkbox"
          aria-label={`Select ${r.sku}`}
          checked={Boolean(selectedMap[r.product_id])}
          onChange={() => toggleSelection(r)}
        />
      ),
    },
    {
      header: "Product",
      accessor: (r) => (
        <div>
          <div className="font-medium">{r.name}</div>
          <div className="font-mono text-xs text-muted-foreground">
            {r.sku} {r.category_name ? `· ${r.category_name}` : ""}
          </div>
        </div>
      ),
    },
    {
      header: "Supplier",
      accessor: (r) => r.supplier_name ?? "Unassigned",
    },
    {
      header: "Stock / ROP",
      className: "text-right tabular-nums",
      accessor: (r) => (
        <div>
          <span className="font-semibold">{r.current_stock}</span>
          <span className="text-xs text-muted-foreground"> / {r.reorder_point}</span>
        </div>
      ),
    },
    {
      header: "Avg/Day",
      className: "text-right tabular-nums",
      accessor: (r) => r.avg_daily_demand,
    },
    {
      header: "Days Left",
      className: "text-right tabular-nums",
      accessor: (r) =>
        r.estimated_days_remaining !== null && r.estimated_days_remaining !== undefined
          ? `${r.estimated_days_remaining}d`
          : "—",
    },
    {
      header: "Suggested Qty",
      className: "text-right font-semibold tabular-nums",
      accessor: (r) => r.suggested_quantity,
    },
    {
      header: "ABC",
      accessor: (r) => <StatusBadge status={r.abc_class} />,
    },
    {
      header: "Health",
      accessor: (r) => <StatusBadge status={r.health_status} />,
    },
    {
      header: "Explain",
      className: "text-right",
      accessor: (r) => (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={`Explain ${r.sku}`}
          onClick={() => setExplainProductId(r.product_id)}
        >
          <HelpCircle className="h-4 w-4" />
        </Button>
      ),
    },
  ];

  const abcColumns: Column<AbcAnalysisItem>[] = [
    {
      header: "Product",
      accessor: (a) => (
        <div>
          <div className="font-medium">{a.name}</div>
          <div className="font-mono text-xs text-muted-foreground">{a.sku}</div>
        </div>
      ),
    },
    {
      header: "Net Units",
      className: "text-right tabular-nums",
      accessor: (a) => a.net_units_sold,
    },
    {
      header: "Net Sales",
      className: "text-right",
      accessor: (a) => <CurrencyDisplay amount={a.net_sales_value} />,
    },
    {
      header: "Share %",
      className: "text-right tabular-nums",
      accessor: (a) => `${a.contribution_pct}%`,
    },
    {
      header: "Cumulative %",
      className: "text-right tabular-nums",
      accessor: (a) => `${a.cumulative_pct}%`,
    },
    {
      header: "Class",
      accessor: (a) => <StatusBadge status={a.abc_class} />,
    },
  ];

  const slowColumns: Column<SlowMovingItem>[] = [
    {
      header: "Product",
      accessor: (s) => (
        <div>
          <div className="font-medium">{s.name}</div>
          <div className="font-mono text-xs text-muted-foreground">{s.sku}</div>
        </div>
      ),
    },
    {
      header: "Stock",
      className: "text-right tabular-nums",
      accessor: (s) => s.current_stock,
    },
    {
      header: "Stock Value",
      className: "text-right",
      accessor: (s) => <CurrencyDisplay amount={s.stock_value} />,
    },
    {
      header: "Sold (Period)",
      className: "text-right tabular-nums",
      accessor: (s) => s.units_sold_in_period,
    },
    {
      header: "Last Sale",
      accessor: (s) =>
        s.last_sale_date ? <DateDisplay value={s.last_sale_date} /> : "Never sold",
    },
    {
      header: "Days Idle",
      className: "text-right tabular-nums",
      accessor: (s) =>
        s.days_since_last_sale !== null && s.days_since_last_sale !== undefined
          ? `${s.days_since_last_sale}d`
          : "Never",
    },
    {
      header: "Classification",
      accessor: (s) => <StatusBadge status={s.classification} />,
    },
  ];

  if (overviewQuery.isLoading) return <TableSkeleton rows={6} />;
  if (overviewQuery.isError || !overviewQuery.data) {
    return (
      <ErrorState
        message={extractErrorMessage(overviewQuery.error)}
        onRetry={() => overviewQuery.refetch()}
      />
    );
  }

  const ov = overviewQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Inventory Planning"
        description="Historical demand analysis, reorder points, ABC prioritization, slow-moving stock, and draft PO generation."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Analysis period"
              value={String(periodDays)}
              onChange={(e) => {
                setPeriodDays(Number(e.target.value));
                setPage(1);
              }}
            >
              <option value="30">Last 30 days</option>
              <option value="60">Last 60 days</option>
              <option value="90">Last 90 days</option>
              <option value="180">Last 180 days</option>
            </Select>
            {canManage && (
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setLeadTimeInput(String(ov.settings.default_lead_time_days));
                  setReviewDaysInput(String(ov.settings.review_period_days));
                  setSafetyDaysInput(String(ov.settings.safety_stock_days));
                  setSlowDaysInput(String(ov.settings.slow_moving_days));
                  setSettingsOpen(true);
                }}
              >
                <Settings2 className="h-4 w-4" />
                Planning Defaults
              </Button>
            )}
            <Button
              type="button"
              variant="outline"
              disabled={exporting}
              onClick={handleExport}
            >
              <Download className="h-4 w-4" />
              {exporting ? "Exporting..." : "Export CSV"}
            </Button>
            {canManage && selectedCount > 0 && (
              <Button
                type="button"
                onClick={() => {
                  setDraftNotes("");
                  setDraftModalOpen(true);
                }}
              >
                <ShoppingBag className="h-4 w-4" />
                Create Draft PO ({selectedCount})
              </Button>
            )}
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Products Analyzed"
          value={ov.total_products_analyzed}
          subtitle={`${ov.insufficient_data_count} insufficient data`}
          icon={Boxes}
        />
        <StatCard
          title="Need Replenishment"
          value={ov.products_requiring_replenishment}
          subtitle={`${ov.critical_stockout_risk_count} critical risk`}
          icon={AlertTriangle}
        />
        <StatCard
          title="Out of Stock"
          value={ov.out_of_stock_count}
          subtitle={`${ov.overstocked_count} overstocked`}
          icon={PackageX}
        />
        <StatCard
          title="Slow / Non-Moving"
          value={ov.slow_moving_count}
          subtitle={`>= ${ov.settings.slow_moving_days}d idle threshold`}
          icon={TrendingUp}
        />
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {(
          [
            ["recommendations", "Replenishment Recommendations"],
            ["analytics", "Demand & ABC Analysis"],
            ["slow_moving", "Slow-Moving Inventory"],
          ] as Array<[PlanningTab, string]>
        ).map(([key, label]) => (
          <Button
            key={key}
            type="button"
            variant={tab === key ? "default" : "ghost"}
            size="sm"
            onClick={() => {
              setTab(key);
              setPage(1);
            }}
          >
            {label}
          </Button>
        ))}
      </div>

      {tab === "recommendations" && (
        <div className="space-y-4">
          <Card>
            <CardContent className="grid gap-3 pt-4 sm:grid-cols-2 lg:grid-cols-5">
              <Input
                placeholder="Search name or SKU..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
              <Select
                value={categoryId}
                onChange={(e) => {
                  setCategoryId(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All Categories</option>
                {(categoriesQuery.data?.items ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
              <Select
                value={supplierId}
                onChange={(e) => {
                  setSupplierId(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All Suppliers</option>
                {(suppliersQuery.data?.items ?? []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
              <Select
                value={healthFilter}
                onChange={(e) => {
                  setHealthFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All Health Statuses</option>
                <option value="OUT_OF_STOCK">Out of Stock</option>
                <option value="CRITICAL">Critical</option>
                <option value="REORDER_REQUIRED">Reorder Required</option>
                <option value="HEALTHY">Healthy</option>
                <option value="OVERSTOCKED">Overstocked</option>
                <option value="INSUFFICIENT_DATA">Insufficient Data</option>
              </Select>
              <Select
                value={abcFilter}
                onChange={(e) => {
                  setAbcFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All ABC Classes</option>
                <option value="A">Class A (Top ~80%)</option>
                <option value="B">Class B (Next ~15%)</option>
                <option value="C">Class C (Remaining ~5%)</option>
              </Select>
            </CardContent>
          </Card>

          {recsQuery.isLoading ? (
            <TableSkeleton rows={6} />
          ) : (recsQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="No matching products"
              description="Adjust your search or filter criteria."
            />
          ) : (
            <DataTable
              columns={recColumns}
              data={recsQuery.data?.items ?? []}
              keyExtractor={(r) => r.product_id}
              page={page}
              totalPages={recsQuery.data?.total_pages ?? 1}
              onPageChange={setPage}
            />
          )}
        </div>
      )}

      {tab === "analytics" && (
        <div className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Daily Demand Trend ({periodDays}d)</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={demandQuery.data?.daily_trend ?? []}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="bucket_date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Area
                      type="monotone"
                      dataKey="units_sold"
                      stroke="#2563eb"
                      fill="#93c5fd"
                      name="Units Sold"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Inventory Health Distribution</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={ov.health_distribution}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="status" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar
                      dataKey="count"
                      fill="#0f172a"
                      name="Products"
                      isAnimationActive={false}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>ABC Inventory Classification (Pareto Net Sales Contribution)</CardTitle>
              <p className="text-xs text-muted-foreground">
                Class A covers the first ~80% of cumulative net sales, Class B the next ~15%,
                and Class C the remaining ~5% (operational heuristic, not a universal rule).
              </p>
            </CardHeader>
            <CardContent>
              {abcQuery.isLoading ? (
                <TableSkeleton rows={5} />
              ) : (abcQuery.data?.items.length ?? 0) === 0 ? (
                <EmptyState
                  title="No ABC records"
                  description="No active products match the selected filter."
                />
              ) : (
                <DataTable
                  columns={abcColumns}
                  data={abcQuery.data?.items ?? []}
                  keyExtractor={(a) => a.product_id}
                  page={page}
                  totalPages={abcQuery.data?.total_pages ?? 1}
                  onPageChange={setPage}
                />
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {tab === "slow_moving" && (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-4">
              <div className="flex gap-3">
                <Input
                  placeholder="Search name or SKU..."
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
                <Select
                  value={slowClass}
                  onChange={(e) => {
                    setSlowClass(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="">All Slow/Non-Moving</option>
                  <option value="NON_MOVING">Never Sold</option>
                  <option value="SLOW_MOVING">Slow-Moving</option>
                </Select>
              </div>
              {slowQuery.data && (
                <div className="text-sm font-medium">
                  Idle Stock Value:{" "}
                  <CurrencyDisplay amount={slowQuery.data.total_slow_moving_stock_value} />
                </div>
              )}
            </CardContent>
          </Card>

          {slowQuery.isLoading ? (
            <TableSkeleton rows={5} />
          ) : (slowQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="No slow-moving stock"
              description="All stocked products have recent sales within the configured threshold."
            />
          ) : (
            <DataTable
              columns={slowColumns}
              data={slowQuery.data?.items ?? []}
              keyExtractor={(s) => s.product_id}
              page={page}
              totalPages={slowQuery.data?.total_pages ?? 1}
              onPageChange={setPage}
            />
          )}
        </div>
      )}

      {/* Calculation Explanation Dialog */}
      <Dialog
        open={Boolean(explainProductId)}
        onClose={() => setExplainProductId(null)}
        title={`Replenishment Explanation${explainQuery.data ? ` — ${explainQuery.data.item.sku}` : ""}`}
        description="Transparent inputs and formulas used for this recommendation."
        maxWidthClass="max-w-xl"
      >
        {explainQuery.isLoading || !explainQuery.data ? (
          <TableSkeleton rows={3} />
        ) : (
          <div className="space-y-3 text-sm">
            <div className="rounded-md bg-slate-50 p-3 space-y-1">
              <div>
                <strong>Status:</strong> <StatusBadge status={explainQuery.data.item.health_status} />
              </div>
              <div className="text-xs text-slate-600">
                {explainQuery.data.item.stockout_risk_reason}
              </div>
            </div>
            <div className="space-y-1 font-mono text-xs rounded-md border p-3">
              <div>Reorder Point: {explainQuery.data.formula_reorder_point}</div>
              <div>Target Stock: {explainQuery.data.formula_target_stock}</div>
              <div>Suggested Qty: {explainQuery.data.formula_suggested_qty}</div>
              {explainQuery.data.demand_stddev && (
                <div>Daily StdDev: {explainQuery.data.demand_stddev}</div>
              )}
            </div>
            <ul className="list-disc pl-5 text-xs text-slate-600 space-y-1">
              {explainQuery.data.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
        )}
      </Dialog>

      {/* Draft Purchase Order Creation Modal */}
      <Dialog
        open={draftModalOpen}
        onClose={() => setDraftModalOpen(false)}
        title="Review Draft Purchase Orders"
        description="Selected items are grouped by supplier into DRAFT purchase orders. Nothing is ordered or received automatically."
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="max-h-64 space-y-2 overflow-y-auto rounded-md border p-2">
            {Object.values(selectedMap).map(({ item, qty, supplierId: supId }) => (
              <div
                key={item.product_id}
                className="flex flex-wrap items-center justify-between gap-2 border-b pb-2 last:border-b-0 last:pb-0 text-sm"
              >
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{item.name}</div>
                  <div className="font-mono text-xs text-muted-foreground">{item.sku}</div>
                </div>
                <Select
                  className="w-44"
                  value={supId}
                  onChange={(e) =>
                    setSelectedMap((prev) => ({
                      ...prev,
                      [item.product_id]: {
                        ...prev[item.product_id],
                        supplierId: e.target.value,
                      },
                    }))
                  }
                >
                  <option value="">Select Supplier...</option>
                  {(suppliersQuery.data?.items ?? []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </Select>
                <Input
                  type="number"
                  min={1}
                  className="w-24 text-right"
                  value={qty}
                  onChange={(e) =>
                    setSelectedMap((prev) => ({
                      ...prev,
                      [item.product_id]: {
                        ...prev[item.product_id],
                        qty: Math.max(1, Number(e.target.value) || 1),
                      },
                    }))
                  }
                />
              </div>
            ))}
          </div>

          <div className="space-y-1">
            <Label>Draft PO Notes</Label>
            <Input
              placeholder="Optional notes for generated draft POs"
              value={draftNotes}
              onChange={(e) => setDraftNotes(e.target.value)}
            />
          </div>

          {missingSupplierCount > 0 && (
            <p className="text-xs text-rose-600">
              {missingSupplierCount} selected item(s) have no supplier assigned. Select a supplier to proceed.
            </p>
          )}

          <div className="flex justify-between items-center">
            <Link to="/purchases" className="text-xs text-blue-600 hover:underline">
              View Purchases
            </Link>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setDraftModalOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={missingSupplierCount > 0 || draftPoMutation.isPending}
                onClick={() => draftPoMutation.mutate()}
              >
                {draftPoMutation.isPending ? "Creating..." : "Create Draft PO(s)"}
              </Button>
            </div>
          </div>
        </div>
      </Dialog>

      {/* Planning Defaults Modal */}
      <Dialog
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        title="Inventory Planning Defaults"
        description="Configure business-wide lead time, review period, safety stock days, and slow-moving threshold."
      >
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Default Lead Time (days)</Label>
              <Input
                type="number"
                min={0}
                value={leadTimeInput}
                onChange={(e) => setLeadTimeInput(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Review Period (days)</Label>
              <Input
                type="number"
                min={1}
                value={reviewDaysInput}
                onChange={(e) => setReviewDaysInput(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Safety Stock (days)</Label>
              <Input
                type="number"
                min={0}
                value={safetyDaysInput}
                onChange={(e) => setSafetyDaysInput(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label>Slow-Moving Threshold (days)</Label>
              <Input
                type="number"
                min={1}
                value={slowDaysInput}
                onChange={(e) => setSlowDaysInput(e.target.value)}
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setSettingsOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={updateSettingsMutation.isPending}
              onClick={() => updateSettingsMutation.mutate()}
            >
              Save Defaults
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
