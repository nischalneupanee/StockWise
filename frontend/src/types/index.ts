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
  outstanding_payable?: string;
  last_purchase_date?: string | null;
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
  outstanding_payable?: string;
  last_purchase_date?: string | null;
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
  outstanding_payable?: string;
  last_purchase_date?: string | null;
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
  outstanding_payable?: string;
  last_purchase_date?: string | null;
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

export type NotificationEventType =
  | "LOW_STOCK"
  | "OUT_OF_STOCK"
  | "STOCK_RECOVERED"
  | "SYSTEM";

export type EmailDeliveryStatus =
  | "NOT_REQUIRED"
  | "PENDING"
  | "SENT"
  | "FAILED";

export interface NotificationItem {
  id: string;
  business_id: string;
  recipient_id: string;
  product_id?: string | null;
  event_type: NotificationEventType;
  title: string;
  message: string;
  product_name_snapshot?: string | null;
  sku_snapshot?: string | null;
  previous_stock?: number | null;
  new_stock?: number | null;
  threshold_snapshot?: number | null;
  is_read: boolean;
  read_at?: string | null;
  is_archived: boolean;
  archived_at?: string | null;
  email_status: EmailDeliveryStatus;
  created_at: string;
}

export type PurchaseFinancialStatus = "UNPAID" | "PARTIALLY_PAID" | "PAID";
export type SupplierPaymentStatus = "POSTED" | "REVERSED";
export type SupplierPaymentMethod =
  | "cash"
  | "bank_transfer"
  | "card"
  | "cheque"
  | "mobile_wallet"
  | "other";
export type SupplierReturnStatus = "DRAFT" | "COMPLETED" | "CANCELLED";
export type SupplierCreditStatus =
  | "NOT_APPLICABLE"
  | "PENDING_CONFIRMATION"
  | "CONFIRMED"
  | "PARTIALLY_ACCEPTED"
  | "REJECTED";

export interface SupplierFinancialSummary {
  supplier_id: string;
  supplier_name: string;
  currency_code: string;
  gross_received_purchase_value: string;
  accepted_supplier_credits: string;
  pending_expected_credits: string;
  net_purchase_liability: string;
  payments_made: string;
  outstanding_payable: string;
  purchase_count: number;
  last_purchase_date?: string | null;
  last_payment_date?: string | null;
}

export interface PurchaseItemFinancialBreakdown {
  purchase_item_id: string;
  product_id: string;
  product_name_snapshot: string;
  sku_snapshot: string;
  ordered_quantity: number;
  received_quantity: number;
  returned_quantity: number;
  net_received_quantity: number;
  returnable_quantity: number;
  available_stock: number;
  unit_cost: string;
  received_value: string;
}

export interface PurchaseFinancialSummary {
  purchase_id: string;
  purchase_number: string;
  supplier_id: string;
  supplier_name: string;
  purchase_status: PurchaseStatus;
  financial_status: PurchaseFinancialStatus;
  ordered_quantity: number;
  received_quantity: number;
  returned_quantity: number;
  net_received_quantity: number;
  received_purchase_value: string;
  accepted_supplier_credits: string;
  pending_expected_credits: string;
  net_purchase_liability: string;
  payments_allocated: string;
  outstanding_payable: string;
  items: PurchaseItemFinancialBreakdown[];
}

export interface SupplierPaymentAllocation {
  id: string;
  purchase_id: string;
  purchase_number?: string | null;
  allocated_amount: string;
  created_at: string;
}

export interface SupplierPayment {
  id: string;
  business_id: string;
  supplier_id: string;
  supplier_name?: string | null;
  payment_number: string;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method: SupplierPaymentMethod;
  reference_number?: string | null;
  notes?: string | null;
  status: SupplierPaymentStatus;
  created_by: string;
  reversed_by?: string | null;
  reversed_at?: string | null;
  reversal_reason?: string | null;
  created_at: string;
  updated_at: string;
  allocations: SupplierPaymentAllocation[];
}

export interface SupplierReturnItem {
  id: string;
  purchase_item_id: string;
  product_id: string;
  product_name_snapshot: string;
  sku_snapshot: string;
  quantity: number;
  unit_cost_snapshot: string;
  line_credit_amount: string;
  reason?: string | null;
}

export interface SupplierReturn {
  id: string;
  business_id: string;
  supplier_id: string;
  supplier_name?: string | null;
  purchase_id: string;
  purchase_number?: string | null;
  return_number: string;
  status: SupplierReturnStatus;
  credit_status: SupplierCreditStatus;
  return_date: string;
  expected_credit_amount: string;
  accepted_credit_amount: string;
  credit_reason?: string | null;
  notes?: string | null;
  created_by: string;
  completed_by?: string | null;
  completed_at?: string | null;
  cancelled_by?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  credit_confirmed_by?: string | null;
  credit_confirmed_at?: string | null;
  created_at: string;
  updated_at: string;
  items: SupplierReturnItem[];
}

export interface SupplierStatementEntry {
  entry_date: string;
  created_at: string;
  entry_type:
    | "PURCHASE_RECEIPT"
    | "SUPPLIER_CREDIT"
    | "SUPPLIER_PAYMENT"
    | "PAYMENT_REVERSAL";
  reference_id: string;
  reference_number: string;
  description: string;
  direction: "INCREASE" | "DECREASE";
  amount: string;
  running_balance: string;
}

export interface SupplierStatementResponse {
  supplier_id: string;
  supplier_name: string;
  currency_code: string;
  opening_balance: string;
  closing_balance: string;
  items: SupplierStatementEntry[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export type InventoryHealthStatus =
  | "OUT_OF_STOCK"
  | "CRITICAL"
  | "REORDER_REQUIRED"
  | "HEALTHY"
  | "OVERSTOCKED"
  | "INSUFFICIENT_DATA";

export type AbcClass = "A" | "B" | "C";
export type SlowMovingClass = "NON_MOVING" | "SLOW_MOVING";

export interface PlanningSettings {
  default_lead_time_days: number;
  review_period_days: number;
  safety_stock_days: number;
  slow_moving_days: number;
  timezone: string;
  currency_code: string;
  currency_symbol: string;
}

export interface InventoryPlanningOverview {
  period_days: number;
  start_date: string;
  end_date: string;
  total_products_analyzed: number;
  products_requiring_replenishment: number;
  critical_stockout_risk_count: number;
  out_of_stock_count: number;
  overstocked_count: number;
  slow_moving_count: number;
  insufficient_data_count: number;
  health_distribution: Array<{ status: InventoryHealthStatus; count: number }>;
  abc_distribution: Array<{
    abc_class: AbcClass;
    product_count: number;
    net_sales_value: string;
    share_pct: string;
  }>;
  settings: PlanningSettings;
}

export interface ReplenishmentRecommendationItem {
  product_id: string;
  name: string;
  sku: string;
  unit: string;
  category_id?: string | null;
  category_name?: string | null;
  supplier_id?: string | null;
  supplier_name?: string | null;
  current_stock: number;
  min_stock_threshold: number;
  units_sold: number;
  avg_daily_demand: string;
  days_with_sales: number;
  last_sale_date?: string | null;
  recent_trend_pct?: string | null;
  lead_time_days: number;
  lead_time_source: string;
  safety_stock: number;
  safety_stock_source: string;
  reorder_point: number;
  target_stock: number;
  suggested_quantity: number;
  estimated_days_remaining?: string | null;
  health_status: InventoryHealthStatus;
  abc_class: AbcClass;
  stockout_risk_reason: string;
  unit_cost: string;
}

export interface ProductPlanningExplanation {
  item: ReplenishmentRecommendationItem;
  period_days: number;
  review_period_days: number;
  demand_stddev?: string | null;
  formula_reorder_point: string;
  formula_target_stock: string;
  formula_suggested_qty: string;
  assumptions: string[];
}

export interface DemandAnalysisResponse {
  period_days: number;
  start_date: string;
  end_date: string;
  total_units_sold: number;
  total_net_sales_value: string;
  daily_trend: Array<{
    bucket_date: string;
    units_sold: number;
    net_sales_value: string;
  }>;
  top_products: ReplenishmentRecommendationItem[];
}

export interface AbcAnalysisItem {
  product_id: string;
  name: string;
  sku: string;
  category_name?: string | null;
  current_stock: number;
  net_units_sold: number;
  net_sales_value: string;
  contribution_pct: string;
  cumulative_pct: string;
  abc_class: AbcClass;
}

export interface AbcAnalysisResponse {
  period_days: number;
  total_net_sales_value: string;
  a_threshold_pct: string;
  b_threshold_pct: string;
  items: AbcAnalysisItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SlowMovingItem {
  product_id: string;
  name: string;
  sku: string;
  category_name?: string | null;
  supplier_name?: string | null;
  current_stock: number;
  unit_cost: string;
  stock_value: string;
  units_sold_in_period: number;
  last_sale_date?: string | null;
  days_since_last_sale?: number | null;
  classification: SlowMovingClass;
}

export interface SlowMovingResponse {
  period_days: number;
  slow_moving_days_threshold: number;
  total_slow_moving_stock_value: string;
  items: SlowMovingItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface DraftPurchaseFromPlanningResponse {
  created_purchases: Array<{
    purchase_id: string;
    purchase_number: string;
    supplier_id: string;
    supplier_name?: string | null;
    item_count: number;
    grand_total: string;
  }>;
}
