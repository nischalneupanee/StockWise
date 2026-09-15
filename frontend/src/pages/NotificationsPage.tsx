import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  Bell,
  Check,
  CheckCheck,
  PackageCheck,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useNavigate } from "react-router-dom";

import { extractErrorMessage } from "@/api/client";
import { notificationsApi } from "@/api/notifications";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { useAuth } from "@/hooks/useAuth";
import type { NotificationEventType, NotificationItem } from "@/types";
import { cn } from "@/utils/cn";

type ReadFilter = "all" | "unread" | "read";

function EventBadge({ type }: { type: NotificationEventType }) {
  if (type === "OUT_OF_STOCK") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">
        <XCircle className="h-3 w-3" /> Out of Stock
      </span>
    );
  }
  if (type === "LOW_STOCK") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
        <AlertTriangle className="h-3 w-3" /> Low Stock
      </span>
    );
  }
  if (type === "STOCK_RECOVERED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">
        <PackageCheck className="h-3 w-3" /> Recovered
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700">
      <Bell className="h-3 w-3" /> System
    </span>
  );
}

export function NotificationsPage() {
  const { can } = useAuth();
  const canWrite = can("notifications:write");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();

  const [readFilter, setReadFilter] = useState<ReadFilter>("all");
  const [eventType, setEventType] = useState<string>("");
  const [page, setPage] = useState(1);

  const isReadParam =
    readFilter === "all" ? undefined : readFilter === "read";

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["notifications", "list", { readFilter, eventType, page }],
    queryFn: () =>
      notificationsApi.list({
        is_read: isReadParam,
        event_type: (eventType as NotificationEventType) || undefined,
        page,
        page_size: 20,
      }),
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) => notificationsApi.markRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const markAllMutation = useMutation({
    mutationFn: notificationsApi.markAllRead,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      showSuccess(`Marked ${res.marked_count} notification(s) as read.`);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const archiveMutation = useMutation({
    mutationFn: (id: string) => notificationsApi.archive(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      showSuccess("Notification archived.");
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const reconcileMutation = useMutation({
    mutationFn: notificationsApi.reconcile,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      showSuccess(
        `Scanned ${res.scanned_count} active products (${res.notifications_created} alert(s) created).`,
      );
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const handleNavigate = (item: NotificationItem) => {
    if (!item.is_read && canWrite) {
      markReadMutation.mutate(item.id);
    }
    if (item.product_id) {
      navigate("/inventory");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Notifications"
        description="Automated low-stock, out-of-stock, and stock recovery alerts."
        actions={
          canWrite ? (
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={reconcileMutation.isPending}
                onClick={() => reconcileMutation.mutate()}
              >
                <RefreshCw className="mr-1.5 h-4 w-4" />
                {reconcileMutation.isPending
                  ? "Checking..."
                  : "Check Stock Alerts"}
              </Button>
              <Button
                size="sm"
                disabled={markAllMutation.isPending}
                onClick={() => markAllMutation.mutate()}
              >
                <CheckCheck className="mr-1.5 h-4 w-4" />
                Mark All Read
              </Button>
            </div>
          ) : undefined
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="inline-flex rounded-md border bg-card p-1">
          {(["all", "unread", "read"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => {
                setReadFilter(tab);
                setPage(1);
              }}
              className={cn(
                "rounded px-3 py-1 text-xs font-medium capitalize transition-colors",
                readFilter === tab
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:text-slate-900",
              )}
            >
              {tab}
            </button>
          ))}
        </div>

        <Select
          value={eventType}
          onChange={(e) => {
            setEventType(e.target.value);
            setPage(1);
          }}
          className="w-48"
          aria-label="Filter by notification type"
        >
          <option value="">All Alert Types</option>
          <option value="LOW_STOCK">Low Stock</option>
          <option value="OUT_OF_STOCK">Out of Stock</option>
          <option value="STOCK_RECOVERED">Stock Recovered</option>
          <option value="SYSTEM">System</option>
        </Select>
      </div>

      {isLoading && <TableSkeleton rows={5} />}

      {isError && (
        <ErrorState
          title="Unable to load notifications"
          message={extractErrorMessage(error)}
          onRetry={() => refetch()}
        />
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          title="No notifications found"
          description="Operational stock alerts will appear here when inventory crosses configured thresholds."
        />
      )}

      {data && data.items.length > 0 && (
        <Card>
          <CardContent className="divide-y p-0">
            {data.items.map((item) => (
              <div
                key={item.id}
                className={cn(
                  "flex flex-col gap-3 p-4 transition-colors sm:flex-row sm:items-center sm:justify-between",
                  !item.is_read && "bg-sky-50/40",
                )}
              >
                <button
                  type="button"
                  onClick={() => handleNavigate(item)}
                  className="flex-1 text-left"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    {!item.is_read && (
                      <span
                        className="h-2 w-2 rounded-full bg-sky-600"
                        aria-label="Unread"
                      />
                    )}
                    <span
                      className={cn(
                        "text-sm",
                        !item.is_read
                          ? "font-semibold text-foreground"
                          : "font-medium text-slate-700",
                      )}
                    >
                      {item.title}
                    </span>
                    <EventBadge type={item.event_type} />
                  </div>
                  <p className="mt-1 text-sm text-muted-foreground">
                    {item.message}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                    <DateDisplay value={item.created_at} includeTime />
                    {item.sku_snapshot && (
                      <span className="font-mono">SKU: {item.sku_snapshot}</span>
                    )}
                  </div>
                </button>

                {canWrite && (
                  <div className="flex items-center gap-1 self-end sm:self-center">
                    {!item.is_read && (
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={markReadMutation.isPending}
                        onClick={() => markReadMutation.mutate(item.id)}
                        title="Mark as read"
                      >
                        <Check className="mr-1 h-3.5 w-3.5" />
                        Read
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={archiveMutation.isPending}
                      onClick={() => archiveMutation.mutate(item.id)}
                      title="Archive notification"
                    >
                      <Archive className="h-4 w-4 text-slate-500" />
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {data && data.total_pages > 1 && (
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>
            Page {data.page} of {data.total_pages} ({data.total} total)
          </span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= data.total_pages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

