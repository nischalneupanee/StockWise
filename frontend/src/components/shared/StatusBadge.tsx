import { cn } from "@/utils/cn";

const STATUS_STYLES: Record<string, string> = {
  active: "bg-emerald-50 text-emerald-700 border-emerald-200",
  in_stock: "bg-emerald-50 text-emerald-700 border-emerald-200",
  COMPLETED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  PAID: "bg-emerald-50 text-emerald-700 border-emerald-200",
  RECEIVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  ACCEPTED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  low_stock: "bg-amber-50 text-amber-700 border-amber-200",
  PARTIALLY_PAID: "bg-amber-50 text-amber-700 border-amber-200",
  PARTIALLY_RECEIVED: "bg-amber-50 text-amber-700 border-amber-200",
  PARTIALLY_RETURNED: "bg-amber-50 text-amber-700 border-amber-200",
  PARTIALLY_REFUNDED: "bg-amber-50 text-amber-700 border-amber-200",
  ORDERED: "bg-blue-50 text-blue-700 border-blue-200",
  DRAFT: "bg-slate-100 text-slate-700 border-slate-200",
  UNPAID: "bg-slate-100 text-slate-700 border-slate-200",
  archived: "bg-slate-100 text-slate-600 border-slate-200",
  out_of_stock: "bg-rose-50 text-rose-700 border-rose-200",
  CANCELLED: "bg-rose-50 text-rose-700 border-rose-200",
  RETURNED: "bg-purple-50 text-purple-700 border-purple-200",
  REFUNDED: "bg-purple-50 text-purple-700 border-purple-200",
};

export function StatusBadge({
  status,
  className,
}: {
  status: string;
  className?: string;
}) {
  const style =
    STATUS_STYLES[status] ?? "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize",
        style,
        className,
      )}
    >
      {status.replace(/_/g, " ").toLowerCase()}
    </span>
  );
}
