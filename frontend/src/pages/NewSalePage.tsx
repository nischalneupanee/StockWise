import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Minus, Plus, Search, ShoppingCart, Trash2 } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { extractErrorMessage, newIdempotencyKey } from "@/api/client";
import { customersApi } from "@/api/customers";
import { productsApi } from "@/api/products";
import { salesApi } from "@/api/sales";
import { CurrencyDisplay } from "@/components/shared/CurrencyDisplay";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useBusinessSettings } from "@/hooks/useBusinessSettings";
import type { PaymentMethod, Product } from "@/types";

interface CartItem {
  product: Product;
  quantity: number;
}

export function NewSalePage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showSuccess, showError } = useToast();
  const { defaultTaxRate } = useBusinessSettings();

  const [search, setSearch] = useState("");
  const [customerSearch, setCustomerSearch] = useState("");
  const [selectedCustomerId, setSelectedCustomerId] = useState("");
  const [cart, setCart] = useState<CartItem[]>([]);
  const [discountAmount, setDiscountAmount] = useState("0.00");
  const [notes, setNotes] = useState("");
  const [payNow, setPayNow] = useState(true);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("cash");
  const [paidAmount, setPaidAmount] = useState("");
  const [idemKey, setIdemKey] = useState(() => newIdempotencyKey());

  const customersQuery = useQuery({
    queryKey: ["customers", "pos", customerSearch],
    queryFn: () =>
      customersApi.list({
        page_size: 25,
        status: "active",
        search: customerSearch || undefined,
      }),
  });

  const productsQuery = useQuery({
    queryKey: ["products", "pos", search],
    queryFn: () =>
      productsApi.list({
        page_size: 20,
        status: "active",
        search: search || undefined,
      }),
  });

  const addToCart = (product: Product) => {
    if (product.current_stock <= 0) return;
    setCart((prev) => {
      const existing = prev.find((c) => c.product.id === product.id);
      if (existing) {
        if (existing.quantity >= product.current_stock) return prev;
        return prev.map((c) =>
          c.product.id === product.id ? { ...c, quantity: c.quantity + 1 } : c,
        );
      }
      return [...prev, { product, quantity: 1 }];
    });
  };

  const updateQty = (productId: string, delta: number) => {
    setCart((prev) =>
      prev.map((c) => {
        if (c.product.id !== productId) return c;
        const next = Math.max(1, Math.min(c.product.current_stock, c.quantity + delta));
        return { ...c, quantity: next };
      }),
    );
  };

  const removeFromCart = (productId: string) => {
    setCart((prev) => prev.filter((c) => c.product.id !== productId));
  };

  const previewTotals = useMemo(() => {
    const subtotal = cart.reduce(
      (acc, c) => acc + Number(c.product.selling_price) * c.quantity,
      0,
    );
    const disc = Math.max(0, Number(discountAmount || 0));
    const taxable = Math.max(0, subtotal - disc);
    const taxRate = Number(defaultTaxRate || 0);
    const tax = (taxable * taxRate) / 100;
    const grandTotal = taxable + tax;
    return { subtotal, disc, taxRate, tax, grandTotal };
  }, [cart, discountAmount, defaultTaxRate]);

  const checkoutMutation = useMutation({
    mutationFn: async () => {
      const draft = await salesApi.createDraft({
        customer_id: selectedCustomerId || null,
        discount_amount: discountAmount || "0.00",
        notes: notes || undefined,
        items: cart.map((c) => ({
          product_id: c.product.id,
          quantity: c.quantity,
        })),
      });
      const initialPayAmt = paidAmount.trim()
        ? paidAmount
        : draft.grand_total;
      return salesApi.complete(
        draft.id,
        payNow && Number(initialPayAmt) > 0
          ? {
              initial_payment: {
                amount: initialPayAmt,
                payment_method: paymentMethod,
              },
            }
          : {},
        idemKey,
      );
    },
    onSuccess: (completed) => {
      queryClient.invalidateQueries({ queryKey: ["sales"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showSuccess(`Sale ${completed.invoice_number} completed.`);
      navigate(`/sales/${completed.id}`);
    },
    onError: (err) => {
      setIdemKey(newIdempotencyKey());
      showError(extractErrorMessage(err));
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Link
            to="/sales"
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Sales
          </Link>
          <h1 className="text-2xl font-bold tracking-tight">Point of Sale Checkout</h1>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Product Catalog Picker */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Select Products</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="relative">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Search products by name, SKU, or barcode..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-9"
              />
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              {productsQuery.data?.items.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  disabled={p.current_stock <= 0}
                  onClick={() => addToCart(p)}
                  className="flex items-center justify-between rounded-md border p-3 text-left transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <div className="min-w-0 pr-2">
                    <p className="truncate text-sm font-medium">{p.name}</p>
                    <p className="font-mono text-xs text-muted-foreground">
                      {p.sku} · Stock: {p.current_stock}
                    </p>
                  </div>
                  <div className="text-right text-sm font-semibold">
                    <CurrencyDisplay amount={p.selling_price} />
                  </div>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Cart & Checkout Summary */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShoppingCart className="h-4 w-4" />
              Cart ({cart.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="rounded-md bg-slate-50 px-3 py-2 text-xs text-muted-foreground">
              Customer: <strong className="text-foreground">Walk-in Customer</strong>
            </div>

            {cart.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Click products on the left to add them to the cart.
              </p>
            ) : (
              <div className="space-y-2.5">
                {cart.map((item) => (
                  <div
                    key={item.product.id}
                    className="flex items-center justify-between gap-2 rounded-md border p-2.5"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">
                        {item.product.name}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        <CurrencyDisplay amount={item.product.selling_price} /> ×{" "}
                        {item.quantity}
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      <Button
                        type="button"
                        variant="outline"
                        size="icon"
                        className="h-7 w-7"
                        onClick={() => updateQty(item.product.id, -1)}
                        aria-label={`Decrease quantity for ${item.product.name}`}
                      >
                        <Minus className="h-3 w-3" />
                      </Button>
                      <span className="w-7 text-center text-sm tabular-nums">
                        {item.quantity}
                      </span>
                      <Button
                        type="button"
                        variant="outline"
                        size="icon"
                        className="h-7 w-7"
                        onClick={() => updateQty(item.product.id, 1)}
                        aria-label={`Increase quantity for ${item.product.name}`}
                      >
                        <Plus className="h-3 w-3" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        onClick={() => removeFromCart(item.product.id)}
                        aria-label={`Remove ${item.product.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2 border-t pt-3">
              <Label htmlFor="pos_customer_search">Customer</Label>
              <Input
                id="pos_customer_search"
                placeholder="Search customer by name, phone, or email..."
                value={customerSearch}
                onChange={(e) => setCustomerSearch(e.target.value)}
              />
              <Select
                aria-label="Select customer"
                value={selectedCustomerId}
                onChange={(e) => setSelectedCustomerId(e.target.value)}
              >
                <option value="">Walk-in Customer (Default)</option>
                {customersQuery.data?.items
                  .filter((c) => !c.is_walk_in)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                      {c.phone ? ` · ${c.phone}` : ""}
                      {c.email ? ` (${c.email})` : ""}
                    </option>
                  ))}
              </Select>
            </div>

            <div className="grid gap-3 border-t pt-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="pos_disc">Order Discount</Label>
                <Input
                  id="pos_disc"
                  value={discountAmount}
                  onChange={(e) => setDiscountAmount(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pos_notes">Notes</Label>
                <Input
                  id="pos_notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-1.5 border-t pt-3 text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Subtotal (Est.)</span>
                <CurrencyDisplay amount={previewTotals.subtotal} />
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">
                  Tax ({previewTotals.taxRate}%)
                </span>
                <CurrencyDisplay amount={previewTotals.tax} />
              </div>
              <div className="flex justify-between text-base font-bold">
                <span>Grand Total</span>
                <CurrencyDisplay amount={previewTotals.grandTotal} />
              </div>
            </div>

            <div className="space-y-3 rounded-md border p-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <input
                  type="checkbox"
                  checked={payNow}
                  onChange={(e) => setPayNow(e.target.checked)}
                />
                Record Initial Payment
              </label>
              {payNow && (
                <div className="grid gap-2 sm:grid-cols-2">
                  <Select
                    aria-label="Payment method"
                    value={paymentMethod}
                    onChange={(e) =>
                      setPaymentMethod(e.target.value as PaymentMethod)
                    }
                  >
                    <option value="cash">Cash</option>
                    <option value="card">Card</option>
                    <option value="bank_transfer">Bank Transfer</option>
                    <option value="mobile_wallet">Mobile Wallet</option>
                    <option value="other">Other</option>
                  </Select>
                  <Input
                    placeholder={previewTotals.grandTotal.toFixed(2)}
                    value={paidAmount}
                    onChange={(e) => setPaidAmount(e.target.value)}
                  />
                </div>
              )}
            </div>

            <Button
              type="button"
              className="w-full"
              disabled={cart.length === 0 || checkoutMutation.isPending}
              onClick={() => checkoutMutation.mutate()}
            >
              {checkoutMutation.isPending
                ? "Completing Sale..."
                : "Complete Sale & Issue Invoice"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
