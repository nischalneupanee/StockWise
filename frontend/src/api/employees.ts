import { apiClient } from "@/api/client";
import type { Employee, PaginatedResponse, RoleName } from "@/types";

export const employeesApi = {
  list: async (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    role?: RoleName;
    is_active?: boolean;
  }): Promise<PaginatedResponse<Employee>> => {
    const res = await apiClient.get<PaginatedResponse<Employee>>("/employees", {
      params,
    });
    return res.data;
  },

  create: async (payload: {
    full_name: string;
    email: string;
    password: string;
    role: RoleName;
    phone?: string;
  }): Promise<Employee> => {
    const res = await apiClient.post<Employee>("/employees", payload);
    return res.data;
  },

  update: async (
    id: string,
    payload: { full_name?: string; phone?: string; role?: RoleName },
  ): Promise<Employee> => {
    const res = await apiClient.patch<Employee>(`/employees/${id}`, payload);
    return res.data;
  },

  updateStatus: async (id: string, is_active: boolean): Promise<Employee> => {
    const res = await apiClient.patch<Employee>(`/employees/${id}/status`, {
      is_active,
    });
    return res.data;
  },
};
