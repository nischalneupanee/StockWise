export function formatCurrency(
  amount: string | number | null | undefined,
  currencyCode = "NPR",
  currencySymbol = "Rs.",
): string {
  const num = Number(amount ?? 0);
  if (Number.isNaN(num)) {
    return `${currencySymbol} 0.00`;
  }
  const formatted = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
  return `${currencySymbol || currencyCode} ${formatted}`;
}

export function formatDateTime(
  isoString: string | null | undefined,
  timezone = "Asia/Kathmandu",
): string {
  if (!isoString) return "—";
  try {
    return new Intl.DateTimeFormat("en-US", {
      timeZone: timezone,
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(isoString));
  } catch {
    return isoString;
  }
}

export function formatDate(
  dateStr: string | null | undefined,
  timezone = "Asia/Kathmandu",
): string {
  if (!dateStr) return "—";
  if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    return dateStr;
  }
  try {
    return new Intl.DateTimeFormat("en-US", {
      timeZone: timezone,
      year: "numeric",
      month: "short",
      day: "2-digit",
    }).format(new Date(dateStr));
  } catch {
    return dateStr;
  }
}
