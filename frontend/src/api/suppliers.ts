import { apiClient } from "@/api/client";
import type { EntityStatus, PaginatedResponse, Supplier } from "@/types";

export const suppliersApi = {
  list: async (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    status?: EntityStatus;
  }): Promise<PaginatedResponse<Supplier>> => {
    const res = await apiClient.get<PaginatedResponse<Supplier>>("/suppliers", {
      params,
    });
    return res.data;
  },

  get: async (id: string): Promise<Supplier> => {
    const res = await apiClient.get<Supplier>(`/suppliers/${id}`);
    return res.data;
  },

  create: async (payload: {
    name: string;
    contact_person?: string;
    email?: string;
    phone?: string;
    address?: string;
    tax_reference?: string;
    notes?: string;
  }): Promise<Supplier> => {
    const res = await apiClient.post<Supplier>("/suppliers", payload);
    return res.data;
  },

  update: async (
    id: string,
    payload: {
      name?: string;
      contact_person?: string;
      email?: string;
      phone?: string;
      address?: string;
      tax_reference?: string;
      notes?: string;
    },
  ): Promise<Supplier> => {
    const res = await apiClient.patch<Supplier>(`/suppliers/${id}`, payload);
    return res.data;
  },

  updateStatus: async (id: string, status: EntityStatus): Promise<Supplier> => {
    const res = await apiClient.patch<Supplier>(`/suppliers/${id}/status`, {
      status,
    });
    return res.data;
  },

  archive: async (id: string): Promise<Supplier> => {
    const res = await apiClient.delete<Supplier>(`/suppliers/${id}`);
    return res.data;
  },
};
