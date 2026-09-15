import { apiClient } from "@/api/client";
import type { EntityStatus, PaginatedResponse, Product } from "@/types";

export interface ProductListParams {
  page?: number;
  page_size?: number;
  search?: string;
  category_id?: string;
  status?: EntityStatus;
  low_stock?: boolean;
  out_of_stock?: boolean;
  sort_by?: string;
  sort_order?: "asc" | "desc";
}

export interface ProductCreatePayload {
  name: string;
  description?: string;
  sku: string;
  barcode?: string;
  category_id?: string;
  purchase_price: string;
  selling_price: string;
  min_stock_threshold: number;
  unit: string;
  opening_stock?: number;
}

export interface ProductUpdatePayload {
  name?: string;
  description?: string;
  sku?: string;
  barcode?: string;
  category_id?: string;
  purchase_price?: string;
  selling_price?: string;
  min_stock_threshold?: number;
  unit?: string;
}

export const productsApi = {
  list: async (params?: ProductListParams): Promise<PaginatedResponse<Product>> => {
    const res = await apiClient.get<PaginatedResponse<Product>>("/products", {
      params,
    });
    return res.data;
  },

  get: async (id: string): Promise<Product> => {
    const res = await apiClient.get<Product>(`/products/${id}`);
    return res.data;
  },

  create: async (payload: ProductCreatePayload): Promise<Product> => {
    const res = await apiClient.post<Product>("/products", payload);
    return res.data;
  },

  update: async (id: string, payload: ProductUpdatePayload): Promise<Product> => {
    const res = await apiClient.patch<Product>(`/products/${id}`, payload);
    return res.data;
  },

  updateStatus: async (id: string, status: EntityStatus): Promise<Product> => {
    const res = await apiClient.patch<Product>(`/products/${id}/status`, {
      status,
    });
    return res.data;
  },

  archive: async (id: string): Promise<Product> => {
    const res = await apiClient.delete<Product>(`/products/${id}`);
    return res.data;
  },
};
