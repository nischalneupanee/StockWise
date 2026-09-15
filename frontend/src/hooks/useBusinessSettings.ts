import { useQuery } from "@tanstack/react-query";

import { settingsApi } from "@/api/settings";
import { useAuth } from "@/hooks/useAuth";

export function useBusinessSettings() {
  const { isAuthenticated } = useAuth();
  const query = useQuery({
    queryKey: ["settings"],
    queryFn: settingsApi.get,
    enabled: isAuthenticated,
    staleTime: 5 * 60 * 1000,
  });

  return {
    ...query,
    currencyCode: query.data?.currency_code ?? "NPR",
    currencySymbol: query.data?.currency_symbol ?? "Rs.",
    timezone: query.data?.timezone ?? "Asia/Kathmandu",
    defaultTaxRate: query.data?.default_tax_rate ?? "0.00",
  };
}
