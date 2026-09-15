import { apiClient } from "@/api/client";
import type {
  AbcAnalysisResponse,
  AbcClass,
  DemandAnalysisResponse,
  DraftPurchaseFromPlanningResponse,
  InventoryHealthStatus,
  InventoryPlanningOverview,
  PaginatedResponse,
  PlanningSettings,
  ProductPlanningExplanation,
  ReplenishmentRecommendationItem,
  SlowMovingClass,
  SlowMovingResponse,
} from "@/types";

export const inventoryPlanningApi = {
  overview: async (periodDays = 30): Promise<InventoryPlanningOverview> => {
    const res = await apiClient.get<InventoryPlanningOverview>(
      "/inventory-planning/overview",
      { params: { period_days: periodDays } },
    );
    return res.data;
  },

  recommendations: async (params?: {
    period_days?: number;
    search?: string;
    category_id?: string;
    supplier_id?: string;
    health_status?: InventoryHealthStatus;
    abc_class?: AbcClass;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<ReplenishmentRecommendationItem>> => {
    const res = await apiClient.get<
      PaginatedResponse<ReplenishmentRecommendationItem>
    >("/inventory-planning/recommendations", { params });
    return res.data;
  },

  demandAnalysis: async (periodDays = 30): Promise<DemandAnalysisResponse> => {
    const res = await apiClient.get<DemandAnalysisResponse>(
      "/inventory-planning/demand-analysis",
      { params: { period_days: periodDays } },
    );
    return res.data;
  },

  abcAnalysis: async (params?: {
    period_days?: number;
    abc_class?: AbcClass;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<AbcAnalysisResponse> => {
    const res = await apiClient.get<AbcAnalysisResponse>(
      "/inventory-planning/abc-analysis",
      { params },
    );
    return res.data;
  },

  slowMoving: async (params?: {
    period_days?: number;
    classification?: SlowMovingClass;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<SlowMovingResponse> => {
    const res = await apiClient.get<SlowMovingResponse>(
      "/inventory-planning/slow-moving",
      { params },
    );
    return res.data;
  },

  explanation: async (
    productId: string,
    periodDays = 30,
  ): Promise<ProductPlanningExplanation> => {
    const res = await apiClient.get<ProductPlanningExplanation>(
      `/inventory-planning/products/${productId}/explanation`,
      { params: { period_days: periodDays } },
    );
    return res.data;
  },

  updateSettings: async (payload: {
    default_lead_time_days?: number;
    review_period_days?: number;
    safety_stock_days?: number;
    slow_moving_days?: number;
  }): Promise<PlanningSettings> => {
    const res = await apiClient.patch<PlanningSettings>(
      "/inventory-planning/settings",
      payload,
    );
    return res.data;
  },

  createDraftPurchases: async (payload: {
    notes?: string;
    items: Array<{
      product_id: string;
      quantity: number;
      supplier_id?: string;
    }>;
  }): Promise<DraftPurchaseFromPlanningResponse> => {
    const res = await apiClient.post<DraftPurchaseFromPlanningResponse>(
      "/inventory-planning/draft-purchases",
      payload,
    );
    return res.data;
  },

  exportCsv: async (
    report: "recommendations" | "abc" | "slow_moving",
    params?: Record<string, string | number | undefined>,
  ): Promise<Blob> => {
    const res = await apiClient.get<Blob>("/inventory-planning/export", {
      params: { ...params, report },
      responseType: "blob",
    });
    return res.data;
  },
};
