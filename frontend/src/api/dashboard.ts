import { apiClient } from "@/api/client";
import type { DashboardOverview, DatePreset } from "@/types";

export const dashboardApi = {
  overview: async (params?: {
    preset?: DatePreset;
    start_date?: string;
    end_date?: string;
  }): Promise<DashboardOverview> => {
    const res = await apiClient.get<DashboardOverview>("/dashboard/overview", {
      params,
    });
    return res.data;
  },
};
