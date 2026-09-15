import { apiClient } from "@/api/client";
import type {
  CustomerReport,
  DatePreset,
  InventoryReport,
  ProductReport,
  PurchaseReport,
  SalesReport,
} from "@/types";

export interface ReportDateParams {
  preset?: DatePreset;
  start_date?: string;
  end_date?: string;
  group_by?: "day" | "week" | "month";
}

export const reportsApi = {
  sales: async (params?: ReportDateParams): Promise<SalesReport> => {
    const res = await apiClient.get<SalesReport>("/reports/sales", { params });
    return res.data;
  },
  inventory: async (params?: ReportDateParams): Promise<InventoryReport> => {
    const res = await apiClient.get<InventoryReport>("/reports/inventory", {
      params,
    });
    return res.data;
  },
  purchases: async (params?: ReportDateParams): Promise<PurchaseReport> => {
    const res = await apiClient.get<PurchaseReport>("/reports/purchases", {
      params,
    });
    return res.data;
  },
  products: async (params?: ReportDateParams): Promise<ProductReport> => {
    const res = await apiClient.get<ProductReport>("/reports/products", {
      params,
    });
    return res.data;
  },
  customers: async (params?: ReportDateParams): Promise<CustomerReport> => {
    const res = await apiClient.get<CustomerReport>("/reports/customers", {
      params,
    });
    return res.data;
  },
  exportReport: async (
    reportType: "sales" | "inventory" | "purchases" | "products" | "customers",
    format: "csv" | "pdf",
    params?: ReportDateParams,
  ): Promise<Blob> => {
    const res = await apiClient.get<Blob>(`/reports/${reportType}/export`, {
      params: { ...params, format },
      responseType: "blob",
    });
    return res.data;
  },
};
