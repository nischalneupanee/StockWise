export type RoleName = "admin" | "manager" | "staff";

export type EntityStatus = "active" | "archived";

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
  detail?: string;
}

export interface UserProfile {
  id: string;
  business_id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  role: RoleName;
  is_active: boolean;
  is_initial_admin: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface BusinessSettings {
  business_id: string;
  business_name: string;
  business_email?: string | null;
  business_phone?: string | null;
  business_address?: string | null;
  logo_url?: string | null;
  tax_id?: string | null;
  currency_code: string;
  currency_symbol: string;
  timezone: string;
  default_tax_rate: string;
  invoice_prefix: string;
  next_invoice_seq: number;
  default_low_stock_threshold: number;
  invoice_footer_note?: string | null;
  updated_at: string;
}

export interface Category {
  id: string;
  business_id: string;
  name: string;
  description?: string | null;
  color?: string | null;
  status: EntityStatus;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
}

export interface Supplier {
  id: string;
  business_id: string;
  name: string;
  contact_person?: string | null;
  email?: string | null;
  phone?: string | null;
  address?: string | null;
  tax_reference?: string | null;
  notes?: string | null;
  status: EntityStatus;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
}

export interface Product {
  id: string;
  business_id: string;
  category_id?: string | null;
  category_name?: string | null;
  name: string;
  description?: string | null;
  sku: string;
  barcode?: string | null;
  purchase_price: string;
  selling_price: string;
  current_stock: number;
  min_stock_threshold: number;
  unit: string;
  image_url?: string | null;
  status: EntityStatus;
  stock_status: "in_stock" | "low_stock" | "out_of_stock";
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
}

export interface InventoryOverviewItem {
  product_id: string;
  name: string;
  sku: string;
  category_id?: string | null;
  category_name?: string | null;
  current_stock: number;
  min_stock_threshold: number;
  purchase_price: string;
  selling_price: string;
  stock_status: "in_stock" | "low_stock" | "out_of_stock";
  unit: string;
}

export interface InventorySummary {
  total_active_products: number;
  total_units_in_stock: number;
  low_stock_count: number;
  out_of_stock_count: number;
  inventory_valuation_cost: string;
  estimated_retail_value: string;
}

export interface InventoryMovement {
  id: string;
  business_id: string;
  product_id: string;
  product_name?: string | null;
  product_sku?: string | null;
  movement_type: string;
  quantity_change: number;
  previous_quantity: number;
  new_quantity: number;
  unit_cost_snapshot?: string | null;
  reference_type?: string | null;
  reference_id?: string | null;
  reason?: string | null;
  actor_id?: string | null;
  created_at: string;
}

export type PurchaseStatus =
  | "DRAFT"
  | "ORDERED"
  | "PARTIALLY_RECEIVED"
  | "RECEIVED"
  | "CANCELLED";

export interface PurchaseItem {
  id: string;
  product_id: string;
  product_name_snapshot: string;
  sku_snapshot: string;
  ordered_quantity: number;
  received_quantity: number;
  outstanding_quantity: number;
  unit_cost: string;
  line_subtotal: string;
  line_total: string;
}

export interface Purchase {
  id: string;
  business_id: string;
  supplier_id: string;
  supplier_name?: string | null;
  purchase_number: string;
  status: PurchaseStatus;
  order_date: string;
  expected_delivery_date?: string | null;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  grand_total: string;
  notes?: string | null;
  created_by: string;
  ordered_by?: string | null;
  cancelled_by?: string | null;
  ordered_at?: string | null;
  received_at?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  created_at: string;
  updated_at: string;
  items: PurchaseItem[];
}

export interface PurchaseListItem {
  id: string;
  business_id: string;
  supplier_id: string;
  supplier_name?: string | null;
  purchase_number: string;
  status: PurchaseStatus;
  order_date: string;
  expected_delivery_date?: string | null;
  grand_total: string;
  created_at: string;
}

export interface PurchaseReceiptItem {
  id: string;
  purchase_item_id: string;
  product_id: string;
  sku_snapshot?: string | null;
  product_name_snapshot?: string | null;
  received_quantity: number;
  actual_unit_cost: string;
  line_total: string;
}

export interface PurchaseReceipt {
  id: string;
  business_id: string;
  purchase_id: string;
  purchase_number?: string | null;
  receipt_number: string;
  received_date: string;
  received_by: string;
  supplier_delivery_ref?: string | null;
  notes?: string | null;
  total_received_value: string;
  created_at: string;
  items: PurchaseReceiptItem[];
}

export type SaleStatus =
  | "DRAFT"
  | "COMPLETED"
  | "CANCELLED"
  | "PARTIALLY_RETURNED"
  | "RETURNED";

export type PaymentStatus =
  | "UNPAID"
  | "PARTIALLY_PAID"
  | "PAID"
  | "PARTIALLY_REFUNDED"
  | "REFUNDED";

export type PaymentMethod =
  | "cash"
  | "card"
  | "bank_transfer"
  | "mobile_wallet"
  | "other";

export interface SaleItem {
  id: string;
  product_id: string;
  product_name_snapshot: string;
  sku_snapshot: string;
  quantity: number;
  unit_price: string;
  unit_cost: string;
  discount_amount: string;
  line_subtotal: string;
  line_total: string;
}

export interface Sale {
  id: string;
  business_id: string;
  customer_id?: string | null;
  customer_name?: string | null;
  invoice_number?: string | null;
  status: SaleStatus;
  payment_status: PaymentStatus;
  subtotal: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  grand_total: string;
  amount_paid: string;
  amount_refunded: string;
  outstanding_balance: string;
  notes?: string | null;
  created_by: string;
  completed_at?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  created_at: string;
  updated_at: string;
  items: SaleItem[];
}

export interface SaleListItem {
  id: string;
  business_id: string;
  customer_id?: string | null;
  customer_name?: string | null;
  invoice_number?: string | null;
  status: SaleStatus;
  payment_status: PaymentStatus;
  grand_total: string;
  amount_paid: string;
  completed_at?: string | null;
  created_at: string;
}

export interface PaymentRecord {
  id: string;
  business_id: string;
  sale_id: string;
  amount: string;
  payment_method: PaymentMethod;
  reference_number?: string | null;
  notes?: string | null;
  recorded_by: string;
  paid_at: string;
}

export interface ReturnItem {
  id: string;
  sale_item_id: string;
  product_id: string;
  product_name_snapshot: string;
  sku_snapshot: string;
  quantity_returned: number;
  unit_price_snapshot: string;
  unit_cost_snapshot: string;
  refund_amount: string;
  restock_eligible: boolean;
  reason?: string | null;
}

export interface SaleReturn {
  id: string;
  business_id: string;
  sale_id: string;
  customer_id?: string | null;
  return_number: string;
  status: string;
  reason: string;
  refund_amount: string;
  processed_by: string;
  processed_at: string;
  created_at: string;
  items: ReturnItem[];
}

export interface RefundRecord {
  id: string;
  business_id: string;
  sale_id: string;
  return_id?: string | null;
  amount: string;
  refund_method: PaymentMethod;
  status: string;
  reference_number?: string | null;
  notes?: string | null;
  recorded_by: string;
  refunded_at: string;
}

export interface InvoiceData {
  invoice_number: string;
  issued_at: string;
  currency_code: string;
  currency_symbol: string;
  business_name: string;
  business_email?: string | null;
  business_phone?: string | null;
  business_address?: string | null;
  business_tax_id?: string | null;
  customer_name: string;
  customer_phone?: string | null;
  customer_email?: string | null;
  customer_address?: string | null;
  status: SaleStatus;
  payment_status: PaymentStatus;
  subtotal: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  grand_total: string;
  amount_paid: string;
  amount_refunded: string;
  outstanding_balance: string;
  notes?: string | null;
  footer_note?: string | null;
  items: SaleItem[];
}

export interface Employee {
  id: string;
  business_id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  role: RoleName;
  is_active: boolean;
  is_initial_admin: boolean;
  last_login_at?: string | null;
  created_at: string;
  updated_at: string;
}

export type DatePreset =
  | "today"
  | "yesterday"
  | "last_7_days"
  | "last_30_days"
  | "this_month"
  | "previous_month"
  | "this_year"
  | "custom";

export interface DashboardOverview {
  period: {
    preset: string;
    start_date: string;
    end_date: string;
    timezone: string;
    prev_start_date: string;
    prev_end_date: string;
  };
  sales: {
    gross_sales: string;
    accepted_returns: string;
    net_sales: string;
    completed_sales_count: number;
    average_order_value: string;
    prev_net_sales: string;
    net_sales_change_pct?: string | null;
  };
  inventory: InventorySummary;
  purchasing: {
    total_purchases: number;
    ordered_value: string;
    received_value: string;
    outstanding_value: string;
    partially_received_count: number;
  };
  customers: {
    total_active_customers: number;
    new_customers: number;
    returning_customers: number;
  };
  financial: {
    payments_collected: string;
    refunds_recorded: string;
    net_collected: string;
    outstanding_receivables: string;
  };
}

export interface SalesReport {
  period: DashboardOverview["period"];
  group_by: "day" | "week" | "month";
  transactions_count: number;
  subtotal: string;
  discounts: string;
  taxes: string;
  gross_sales: string;
  accepted_returns: string;
  net_sales: string;
  average_order_value: string;
  payments_collected: string;
  refunds_recorded: string;
  outstanding_receivables: string;
  time_series: Array<{
    bucket_date: string;
    transactions_count: number;
    gross_sales: string;
    discounts: string;
    taxes: string;
  }>;
  by_payment_method: Array<{
    payment_method: string;
    transactions_count: number;
    amount_collected: string;
  }>;
  by_payment_status: Record<string, number>;
  top_products_by_quantity: Array<{
    product_id: string;
    sku: string;
    product_name: string;
    quantity_sold: number;
    revenue: string;
  }>;
  top_products_by_revenue: Array<{
    product_id: string;
    sku: string;
    product_name: string;
    quantity_sold: number;
    revenue: string;
  }>;
  by_category: Array<{
    category_id?: string | null;
    category_name: string;
    quantity_sold: number;
    revenue: string;
  }>;
  by_customer: Array<{
    customer_id?: string | null;
    customer_name: string;
    orders_count: number;
    gross_sales: string;
  }>;
}

export interface InventoryReport {
  period: DashboardOverview["period"];
  summary: InventorySummary;
  archived_products_count: number;
  zero_cost_stocked_products_count: number;
  movement_summary: {
    received_units: number;
    sold_units: number;
    returned_units: number;
    adjusted_net_units: number;
  };
  by_category: Array<{
    category_id?: string | null;
    category_name: string;
    product_count: number;
    total_units: number;
    valuation_cost: string;
    estimated_retail_value: string;
  }>;
  low_stock_products: InventoryOverviewItem[];
  out_of_stock_products: InventoryOverviewItem[];
  no_recent_movement_products: InventoryOverviewItem[];
}

export interface PurchaseReport {
  period: DashboardOverview["period"];
  purchase_count: number;
  ordered_value: string;
  received_value: string;
  outstanding_value: string;
  partially_received_count: number;
  cancelled_count: number;
  by_status: Record<string, number>;
  by_supplier: Array<{
    supplier_id: string;
    supplier_name: string;
    purchase_count: number;
    ordered_value: string;
    received_value: string;
  }>;
  received_by_product: Array<{
    product_id: string;
    sku: string;
    product_name: string;
    received_quantity: number;
    received_value: string;
  }>;
  trends: Array<{
    order_date: string;
    purchase_count: number;
    ordered_value: string;
  }>;
}

export interface ProductReport {
  period: DashboardOverview["period"];
  best_selling: Array<{
    product_id: string;
    sku: string;
    name: string;
    category_name?: string | null;
    current_stock: number;
    min_stock_threshold: number;
    quantity_sold: number;
    revenue: string;
  }>;
  slow_moving: Array<{
    product_id: string;
    sku: string;
    name: string;
    category_name?: string | null;
    current_stock: number;
    min_stock_threshold: number;
    quantity_sold: number;
    revenue: string;
  }>;
  no_sales_in_period: Array<{
    product_id: string;
    sku: string;
    name: string;
    category_name?: string | null;
    current_stock: number;
    min_stock_threshold: number;
    quantity_sold: number;
    revenue: string;
  }>;
  low_stock: Array<{
    product_id: string;
    sku: string;
    name: string;
    category_name?: string | null;
    current_stock: number;
    min_stock_threshold: number;
    quantity_sold: number;
    revenue: string;
  }>;
  category_performance: SalesReport["by_category"];
}

export interface CustomerReport {
  period: DashboardOverview["period"];
  total_active_customers: number;
  new_customers: number;
  returning_customers: number;
  top_customers: Array<{
    customer_id?: string | null;
    customer_name: string;
    orders_count: number;
    gross_sales: string;
    average_order_value: string;
    outstanding_balance: string;
  }>;
}

export interface Customer {
  id: string;
  business_id: string;
  name: string;
  email?: string | null;
  phone?: string | null;
  address?: string | null;
  notes?: string | null;
  is_walk_in: boolean;
  status: EntityStatus;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
}

export interface CustomerStatistics {
  total_completed_sales: number;
  gross_sales_total: string;
  accepted_returns_total: string;
  net_sales_total: string;
  average_order_value: string;
  payments_collected_total: string;
  refunds_recorded_total: string;
  outstanding_balance_total: string;
  last_purchase_at?: string | null;
}

export interface CustomerPurchaseHistoryItem {
  id: string;
  invoice_number?: string | null;
  status: SaleStatus;
  payment_status: PaymentStatus;
  grand_total: string;
  amount_paid: string;
  amount_refunded: string;
  outstanding_balance: string;
  completed_at?: string | null;
  created_at: string;
}

export interface CustomerHistoryResponse {
  customer: Customer;
  statistics: CustomerStatistics;
  recent_sales: PaginatedResponse<CustomerPurchaseHistoryItem>;
}
