import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import { formatCurrency } from "@/utils/format";

export function CurrencyDisplay({
  amount,
  className = "tabular-nums",
}: {
  amount: string | number | null | undefined;
  className?: string;
}) {
  const { currencyCode, currencySymbol } = useBusinessSettings();
  return (
    <span className={className}>
      {formatCurrency(amount, currencyCode, currencySymbol)}
    </span>
  );
}
