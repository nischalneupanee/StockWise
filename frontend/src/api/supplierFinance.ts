import { apiClient, newIdempotencyKey } from "@/api/client";
import type {
  PaginatedResponse,
  PurchaseFinancialSummary,
  SupplierCreditStatus,
  SupplierFinancialSummary,
  SupplierPayment,
  SupplierPaymentMethod,
  SupplierPaymentStatus,
  SupplierReturn,
  SupplierReturnStatus,
  SupplierStatementResponse,
} from "@/types";

export const supplierFinanceApi = {
  getSupplierSummary: async (
    supplierId: string,
  ): Promise<SupplierFinancialSummary> => {
    const res = await apiClient.get<SupplierFinancialSummary>(
      `/suppliers/${supplierId}/financial-summary`,
    );
    return res.data;
  },

  getSupplierStatement: async (
    supplierId: string,
    params?: {
      start_date?: string;
      end_date?: string;
      page?: number;
      page_size?: number;
    },
  ): Promise<SupplierStatementResponse> => {
    const res = await apiClient.get<SupplierStatementResponse>(
      `/suppliers/${supplierId}/statement`,
      { params },
    );
    return res.data;
  },

  exportStatement: async (
    supplierId: string,
    format: "csv" | "pdf",
    params?: {
      start_date?: string;
      end_date?: string;
    },
  ): Promise<Blob> => {
    const res = await apiClient.get<Blob>(
      `/suppliers/${supplierId}/statement/export`,
      {
        params: { ...params, format },
        responseType: "blob",
      },
    );
    return res.data;
  },

  getPurchaseSummary: async (
    purchaseId: string,
  ): Promise<PurchaseFinancialSummary> => {
    const res = await apiClient.get<PurchaseFinancialSummary>(
      `/purchases/${purchaseId}/financial-summary`,
    );
    return res.data;
  },

  listPayments: async (params?: {
    supplier_id?: string;
    purchase_id?: string;
    status?: SupplierPaymentStatus;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<SupplierPayment>> => {
    const res = await apiClient.get<PaginatedResponse<SupplierPayment>>(
      "/supplier-payments",
      { params },
    );
    return res.data;
  },

  createPayment: async (
    payload: {
      supplier_id: string;
      payment_date: string;
      amount: string;
      payment_method: SupplierPaymentMethod;
      reference_number?: string;
      notes?: string;
      allocations: Array<{ purchase_id: string; allocated_amount: string }>;
    },
    idempotencyKey?: string,
  ): Promise<SupplierPayment> => {
    const res = await apiClient.post<SupplierPayment>(
      "/supplier-payments",
      payload,
      {
        headers: {
          "Idempotency-Key": idempotencyKey ?? newIdempotencyKey(),
        },
      },
    );
    return res.data;
  },

  reversePayment: async (
    paymentId: string,
    reason: string,
    idempotencyKey?: string,
  ): Promise<SupplierPayment> => {
    const res = await apiClient.post<SupplierPayment>(
      `/supplier-payments/${paymentId}/reverse`,
      { reason },
      {
        headers: {
          "Idempotency-Key": idempotencyKey ?? newIdempotencyKey(),
        },
      },
    );
    return res.data;
  },

  listReturns: async (params?: {
    supplier_id?: string;
    purchase_id?: string;
    status?: SupplierReturnStatus;
    credit_status?: SupplierCreditStatus;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse<SupplierReturn>> => {
    const res = await apiClient.get<PaginatedResponse<SupplierReturn>>(
      "/supplier-returns",
      { params },
    );
    return res.data;
  },

  createReturnDraft: async (payload: {
    purchase_id: string;
    return_date: string;
    notes?: string;
    items: Array<{
      purchase_item_id: string;
      quantity: number;
      reason?: string;
    }>;
  }): Promise<SupplierReturn> => {
    const res = await apiClient.post<SupplierReturn>(
      "/supplier-returns",
      payload,
    );
    return res.data;
  },

  completeReturn: async (
    returnId: string,
    idempotencyKey?: string,
  ): Promise<SupplierReturn> => {
    const res = await apiClient.post<SupplierReturn>(
      `/supplier-returns/${returnId}/complete`,
      {},
      {
        headers: {
          "Idempotency-Key": idempotencyKey ?? newIdempotencyKey(),
        },
      },
    );
    return res.data;
  },

  cancelReturnDraft: async (
    returnId: string,
    reason: string,
  ): Promise<SupplierReturn> => {
    const res = await apiClient.post<SupplierReturn>(
      `/supplier-returns/${returnId}/cancel`,
      { reason },
    );
    return res.data;
  },

  decideCredit: async (
    returnId: string,
    payload: {
      decision: "CONFIRMED" | "PARTIALLY_ACCEPTED" | "REJECTED";
      accepted_credit_amount?: string;
      reason?: string;
    },
  ): Promise<SupplierReturn> => {
    const res = await apiClient.post<SupplierReturn>(
      `/supplier-returns/${returnId}/credit-decision`,
      payload,
    );
    return res.data;
  },
};
