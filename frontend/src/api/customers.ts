import { apiClient } from "@/api/client";
import type {
  Customer,
  CustomerHistoryResponse,
  EntityStatus,
  PaginatedResponse,
} from "@/types";

export interface CustomerListParams {
  page?: number;
  page_size?: number;
  search?: string;
  status?: EntityStatus;
  sort_by?: "name" | "created_at" | "status";
  sort_order?: "asc" | "desc";
}

export interface CustomerPayload {
  name: string;
  email?: string;
  phone?: string;
  address?: string;
  notes?: string;
}

export const customersApi = {
  list: async (params?: CustomerListParams): Promise<PaginatedResponse<Customer>> => {
    const res = await apiClient.get<PaginatedResponse<Customer>>("/customers", {
      params,
    });
    return res.data;
  },

  get: async (id: string): Promise<Customer> => {
    const res = await apiClient.get<Customer>(`/customers/${id}`);
    return res.data;
  },

  history: async (
    id: string,
    params?: { page?: number; page_size?: number },
  ): Promise<CustomerHistoryResponse> => {
    const res = await apiClient.get<CustomerHistoryResponse>(
      `/customers/${id}/history`,
      { params },
    );
    return res.data;
  },

  create: async (payload: CustomerPayload): Promise<Customer> => {
    const res = await apiClient.post<Customer>("/customers", payload);
    return res.data;
  },

  update: async (id: string, payload: Partial<CustomerPayload>): Promise<Customer> => {
    const res = await apiClient.patch<Customer>(`/customers/${id}`, payload);
    return res.data;
  },

  updateStatus: async (id: string, status: EntityStatus): Promise<Customer> => {
    const res = await apiClient.patch<Customer>(`/customers/${id}/status`, {
      status,
    });
    return res.data;
  },

  archive: async (id: string): Promise<Customer> => {
    const res = await apiClient.delete<Customer>(`/customers/${id}`);
    return res.data;
  },
};
