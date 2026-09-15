import { apiClient } from "@/api/client";
import type { BusinessSettings } from "@/types";

export const settingsApi = {
  get: async (): Promise<BusinessSettings> => {
    const res = await apiClient.get<BusinessSettings>("/settings");
    return res.data;
  },

  update: async (payload: {
    business_name?: string;
    business_email?: string;
    business_phone?: string;
    business_address?: string;
    tax_id?: string;
    currency_code?: string;
    currency_symbol?: string;
    timezone?: string;
    default_tax_rate?: string;
    invoice_prefix?: string;
    default_low_stock_threshold?: number;
    invoice_footer_note?: string;
  }): Promise<BusinessSettings> => {
    const res = await apiClient.patch<BusinessSettings>("/settings", payload);
    return res.data;
  },
};
