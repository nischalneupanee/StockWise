import type { LucideIcon } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/utils/cn";

interface StatCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon?: LucideIcon;
  trendPct?: string | null;
  className?: string;
}

export function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  trendPct,
  className,
}: StatCardProps) {
  const trendNum = trendPct ? Number(trendPct) : null;
  return (
    <Card className={cn("", className)}>
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {title}
            </p>
            <p className="mt-2 text-xl font-bold tracking-tight tabular-nums text-foreground xl:text-2xl">
              {value}
            </p>
          </div>
          {Icon && (
            <div className="rounded-md bg-slate-100 p-2 text-slate-600">
              <Icon className="h-4 w-4" aria-hidden="true" />
            </div>
          )}
        </div>
        {(subtitle || trendPct) && (
          <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
            {trendNum !== null && !Number.isNaN(trendNum) && (
              <span
                className={cn(
                  "font-medium tabular-nums",
                  trendNum >= 0 ? "text-emerald-600" : "text-rose-600",
                )}
              >
                {trendNum >= 0 ? `+${trendPct}%` : `${trendPct}%`}
              </span>
            )}
            {subtitle && <span className="truncate">{subtitle}</span>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
