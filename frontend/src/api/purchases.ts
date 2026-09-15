import { apiClient } from "@/api/client";
import type {
  PaginatedResponse,
  Purchase,
  PurchaseListItem,
  PurchaseReceipt,
  PurchaseStatus,
} from "@/types";

export const purchasesApi = {
  list: async (params?: {
    page?: number;
    page_size?: number;
    supplier_id?: string;
    status?: PurchaseStatus;
    purchase_number?: string;
  }): Promise<PaginatedResponse<PurchaseListItem>> => {
    const res = await apiClient.get<PaginatedResponse<PurchaseListItem>>(
      "/purchases",
      { params },
    );
    return res.data;
  },

  get: async (id: string): Promise<Purchase> => {
    const res = await apiClient.get<Purchase>(`/purchases/${id}`);
    return res.data;
  },

  create: async (payload: {
    supplier_id: string;
    order_date: string;
    expected_delivery_date?: string;
    discount_amount?: string;
    tax_amount?: string;
    notes?: string;
    items: Array<{
      product_id: string;
      ordered_quantity: number;
      unit_cost: string;
    }>;
  }): Promise<Purchase> => {
    const res = await apiClient.post<Purchase>("/purchases", payload);
    return res.data;
  },

  updateDraft: async (
    id: string,
    payload: {
      supplier_id?: string;
      order_date?: string;
      expected_delivery_date?: string;
      discount_amount?: string;
      tax_amount?: string;
      notes?: string;
      items?: Array<{
        product_id: string;
        ordered_quantity: number;
        unit_cost: string;
      }>;
    },
  ): Promise<Purchase> => {
    const res = await apiClient.patch<Purchase>(`/purchases/${id}`, payload);
    return res.data;
  },

  order: async (id: string): Promise<Purchase> => {
    const res = await apiClient.post<Purchase>(`/purchases/${id}/order`, {});
    return res.data;
  },

  cancel: async (id: string, reason: string): Promise<Purchase> => {
    const res = await apiClient.post<Purchase>(`/purchases/${id}/cancel`, {
      reason,
    });
    return res.data;
  },

  receive: async (
    purchaseId: string,
    payload: {
      received_date: string;
      supplier_delivery_ref?: string;
      notes?: string;
      items: Array<{
        purchase_item_id: string;
        received_quantity: number;
        actual_unit_cost?: string;
      }>;
    },
    idempotencyKey: string,
  ): Promise<PurchaseReceipt> => {
    const res = await apiClient.post<PurchaseReceipt>(
      `/purchases/${purchaseId}/receipts`,
      payload,
      { headers: { "Idempotency-Key": idempotencyKey } },
    );
    return res.data;
  },

  listReceipts: async (purchaseId: string): Promise<PurchaseReceipt[]> => {
    const res = await apiClient.get<PurchaseReceipt[]>(
      `/purchases/${purchaseId}/receipts`,
    );
    return res.data;
  },

  supplierHistory: async (
    supplierId: string,
    params?: { page?: number; page_size?: number },
  ): Promise<PaginatedResponse<PurchaseListItem>> => {
    const res = await apiClient.get<PaginatedResponse<PurchaseListItem>>(
      `/purchases/suppliers/${supplierId}/history`,
      { params },
    );
    return res.data;
  },
};
