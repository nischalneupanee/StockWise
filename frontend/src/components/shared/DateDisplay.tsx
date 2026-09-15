import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import { formatDate, formatDateTime } from "@/utils/format";

export function DateDisplay({
  value,
  includeTime = false,
}: {
  value: string | null | undefined;
  includeTime?: boolean;
}) {
  const { timezone } = useBusinessSettings();
  return (
    <span>
      {includeTime ? formatDateTime(value, timezone) : formatDate(value, timezone)}
    </span>
  );
}
