import { apiClient } from "@/api/client";
import type {
  InvoiceData,
  PaginatedResponse,
  PaymentMethod,
  PaymentRecord,
  PaymentStatus,
  RefundRecord,
  Sale,
  SaleListItem,
  SaleReturn,
  SaleStatus,
} from "@/types";

export const salesApi = {
  list: async (params?: {
    page?: number;
    page_size?: number;
    search?: string;
    status?: SaleStatus;
    payment_status?: PaymentStatus;
  }): Promise<PaginatedResponse<SaleListItem>> => {
    const res = await apiClient.get<PaginatedResponse<SaleListItem>>("/sales", {
      params,
    });
    return res.data;
  },

  get: async (id: string): Promise<Sale> => {
    const res = await apiClient.get<Sale>(`/sales/${id}`);
    return res.data;
  },

  createDraft: async (payload: {
    customer_id?: string | null;
    discount_amount?: string;
    tax_rate?: string;
    notes?: string;
    items: Array<{
      product_id: string;
      quantity: number;
      unit_price?: string;
      discount_amount?: string;
    }>;
  }): Promise<Sale> => {
    const res = await apiClient.post<Sale>("/sales", payload);
    return res.data;
  },

  complete: async (
    saleId: string,
    payload: {
      initial_payment?: {
        amount: string;
        payment_method: PaymentMethod;
        reference_number?: string;
        notes?: string;
      };
    },
    idempotencyKey: string,
  ): Promise<Sale> => {
    const res = await apiClient.post<Sale>(`/sales/${saleId}/complete`, payload, {
      headers: { "Idempotency-Key": idempotencyKey },
    });
    return res.data;
  },

  cancel: async (
    saleId: string,
    payload: {
      reason: string;
      refund_collected_payments?: boolean;
      refund_method?: PaymentMethod;
    },
    idempotencyKey: string,
  ): Promise<Sale> => {
    const res = await apiClient.post<Sale>(`/sales/${saleId}/cancel`, payload, {
      headers: { "Idempotency-Key": idempotencyKey },
    });
    return res.data;
  },

  recordPayment: async (
    saleId: string,
    payload: {
      amount: string;
      payment_method: PaymentMethod;
      reference_number?: string;
      notes?: string;
    },
    idempotencyKey: string,
  ): Promise<PaymentRecord> => {
    const res = await apiClient.post<PaymentRecord>(
      `/sales/${saleId}/payments`,
      payload,
      { headers: { "Idempotency-Key": idempotencyKey } },
    );
    return res.data;
  },

  listPayments: async (saleId: string): Promise<PaymentRecord[]> => {
    const res = await apiClient.get<PaymentRecord[]>(`/sales/${saleId}/payments`);
    return res.data;
  },

  getInvoice: async (saleId: string): Promise<InvoiceData> => {
    const res = await apiClient.get<InvoiceData>(`/sales/${saleId}/invoice`);
    return res.data;
  },

  downloadInvoicePdf: async (saleId: string): Promise<Blob> => {
    const res = await apiClient.get<Blob>(`/sales/${saleId}/invoice/pdf`, {
      responseType: "blob",
    });
    return res.data;
  },

  createReturn: async (
    saleId: string,
    payload: {
      reason: string;
      issue_refund?: boolean;
      refund_method?: PaymentMethod;
      items: Array<{
        sale_item_id: string;
        quantity_returned: number;
        restock_eligible: boolean;
        reason?: string;
      }>;
    },
    idempotencyKey: string,
  ): Promise<SaleReturn> => {
    const res = await apiClient.post<SaleReturn>(
      `/sales/${saleId}/returns`,
      payload,
      { headers: { "Idempotency-Key": idempotencyKey } },
    );
    return res.data;
  },

  listReturns: async (saleId: string): Promise<SaleReturn[]> => {
    const res = await apiClient.get<SaleReturn[]>(`/sales/${saleId}/returns`);
    return res.data;
  },

  recordRefund: async (
    saleId: string,
    payload: {
      return_id?: string;
      amount: string;
      refund_method: PaymentMethod;
      reference_number?: string;
      notes?: string;
    },
    idempotencyKey: string,
  ): Promise<RefundRecord> => {
    const res = await apiClient.post<RefundRecord>(
      `/sales/${saleId}/refunds`,
      payload,
      { headers: { "Idempotency-Key": idempotencyKey } },
    );
    return res.data;
  },

  listRefunds: async (saleId: string): Promise<RefundRecord[]> => {
    const res = await apiClient.get<RefundRecord[]>(`/sales/${saleId}/refunds`);
    return res.data;
  },
};
