import { apiClient } from "@/api/client";
import type {
  InventoryMovement,
  InventoryOverviewItem,
  InventorySummary,
  PaginatedResponse,
} from "@/types";

export const inventoryApi = {
  overview: async (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    category_id?: string;
  }): Promise<PaginatedResponse<InventoryOverviewItem>> => {
    const res = await apiClient.get<PaginatedResponse<InventoryOverviewItem>>(
      "/inventory",
      { params },
    );
    return res.data;
  },

  summary: async (): Promise<InventorySummary> => {
    const res = await apiClient.get<InventorySummary>("/inventory/summary");
    return res.data;
  },

  lowStock: async (params?: {
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<InventoryOverviewItem>> => {
    const res = await apiClient.get<PaginatedResponse<InventoryOverviewItem>>(
      "/inventory/low-stock",
      { params },
    );
    return res.data;
  },

  outOfStock: async (params?: {
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<InventoryOverviewItem>> => {
    const res = await apiClient.get<PaginatedResponse<InventoryOverviewItem>>(
      "/inventory/out-of-stock",
      { params },
    );
    return res.data;
  },

  movements: async (params?: {
    page?: number;
    page_size?: number;
    product_id?: string;
    movement_type?: string;
  }): Promise<PaginatedResponse<InventoryMovement>> => {
    const res = await apiClient.get<PaginatedResponse<InventoryMovement>>(
      "/inventory/movements",
      { params },
    );
    return res.data;
  },

  adjustStock: async (
    payload: {
      product_id: string;
      mode: "INCREASE" | "DECREASE" | "SET";
      quantity: number;
      reason: string;
    },
    idempotencyKey: string,
  ) => {
    const res = await apiClient.post("/inventory/adjustments", payload, {
      headers: { "Idempotency-Key": idempotencyKey },
    });
    return res.data;
  },
};
