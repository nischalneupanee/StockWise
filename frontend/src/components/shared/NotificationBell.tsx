import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, CheckCheck, PackageCheck, XCircle } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { notificationsApi } from "@/api/notifications";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/useAuth";
import type { NotificationEventType, NotificationItem } from "@/types";
import { cn } from "@/utils/cn";

function EventIcon({ type }: { type: NotificationEventType }) {
  if (type === "OUT_OF_STOCK") {
    return <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />;
  }
  if (type === "LOW_STOCK") {
    return <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />;
  }
  return <PackageCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />;
}

export function NotificationBell() {
  const { can } = useAuth();
  const canRead = can("notifications:read");
  const canWrite = can("notifications:write");
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    };
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    window.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      window.removeEventListener("keydown", handleEsc);
    };
  }, [open]);

  const unreadQuery = useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: notificationsApi.unreadCount,
    enabled: canRead,
    refetchInterval: 60_000,
  });

  const recentQuery = useQuery({
    queryKey: ["notifications", "recent"],
    queryFn: () => notificationsApi.list({ page: 1, page_size: 5 }),
    enabled: canRead && open,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) => notificationsApi.markRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: notificationsApi.markAllRead,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  if (!canRead) return null;

  const unread = unreadQuery.data?.unread_count ?? 0;
  const badgeText = unread > 99 ? "99+" : String(unread);

  const handleItemClick = (item: NotificationItem) => {
    if (!item.is_read && canWrite) {
      markReadMutation.mutate(item.id);
    }
    setOpen(false);
    if (item.product_id) {
      navigate("/inventory");
    } else {
      navigate("/notifications");
    }
  };

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-label={
          unread > 0
            ? `Notifications (${unread} unread)`
            : "Notifications"
        }
        aria-expanded={open}
        className="relative rounded-md p-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      >
        <Bell className="h-5 w-5" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold leading-none text-white">
            {badgeText}
          </span>
        )}
      </button>

      {open && (
        <div
          role="region"
          aria-label="Recent notifications"
          className="absolute right-0 z-50 mt-2 w-80 rounded-lg border bg-card shadow-lg sm:w-96"
        >
          <div className="flex items-center justify-between border-b px-4 py-3">
            <span className="text-sm font-semibold text-foreground">
              Notifications
            </span>
            {canWrite && unread > 0 && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                disabled={markAllMutation.isPending}
                onClick={() => markAllMutation.mutate()}
              >
                <CheckCheck className="mr-1 h-3.5 w-3.5" />
                Mark all read
              </Button>
            )}
          </div>

          <div className="max-h-80 divide-y overflow-y-auto">
            {recentQuery.isLoading ? (
              <div className="p-4 text-center text-xs text-muted-foreground">
                Loading notifications...
              </div>
            ) : !recentQuery.data?.items.length ? (
              <div className="p-6 text-center text-xs text-muted-foreground">
                No notifications yet.
              </div>
            ) : (
              recentQuery.data.items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleItemClick(item)}
                  className={cn(
                    "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-slate-50",
                    !item.is_read && "bg-sky-50/50",
                  )}
                >
                  <EventIcon type={item.event_type} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p
                        className={cn(
                          "truncate text-xs",
                          !item.is_read
                            ? "font-semibold text-foreground"
                            : "font-medium text-slate-700",
                        )}
                      >
                        {item.title}
                      </p>
                      {!item.is_read && (
                        <span
                          className="h-2 w-2 shrink-0 rounded-full bg-sky-600"
                          aria-label="Unread"
                        />
                      )}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">
                      {item.message}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      <DateDisplay value={item.created_at} includeTime />
                    </p>
                  </div>
                </button>
              ))
            )}
          </div>

          <div className="border-t px-4 py-2.5 text-center">
            <Link
              to="/notifications"
              onClick={() => setOpen(false)}
              className="text-xs font-medium text-primary hover:underline"
            >
              View all notifications
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

