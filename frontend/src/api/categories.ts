import { apiClient } from "@/api/client";
import type { Category, EntityStatus, PaginatedResponse } from "@/types";

export const categoriesApi = {
  list: async (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    status?: EntityStatus;
  }): Promise<PaginatedResponse<Category>> => {
    const res = await apiClient.get<PaginatedResponse<Category>>("/categories", {
      params,
    });
    return res.data;
  },

  create: async (payload: {
    name: string;
    description?: string;
    color?: string;
  }): Promise<Category> => {
    const res = await apiClient.post<Category>("/categories", payload);
    return res.data;
  },

  update: async (
    id: string,
    payload: { name?: string; description?: string; color?: string },
  ): Promise<Category> => {
    const res = await apiClient.patch<Category>(`/categories/${id}`, payload);
    return res.data;
  },

  updateStatus: async (id: string, status: EntityStatus): Promise<Category> => {
    const res = await apiClient.patch<Category>(`/categories/${id}/status`, {
      status,
    });
    return res.data;
  },

  remove: async (id: string): Promise<{ message: string }> => {
    const res = await apiClient.delete<{ message: string }>(`/categories/${id}`);
    return res.data;
  },
};
