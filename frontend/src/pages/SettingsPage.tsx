import { useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Save } from "lucide-react";
import { settingsApi } from "@/api/settings";
import { PageHeader } from "@/components/shared/PageHeader";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { ErrorState } from "@/components/shared/ErrorState";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { extractErrorMessage } from "@/api/client";

const settingsSchema = z.object({
  business_name: z.string().trim().min(2, "Business name is required"),
  business_email: z
    .string()
    .trim()
    .email("Invalid email address")
    .or(z.literal("")),
  business_phone: z.string().trim().optional(),
  business_address: z.string().trim().optional(),
  tax_id: z.string().trim().optional(),
  currency_code: z.string().trim().min(3).max(3),
  currency_symbol: z.string().trim().min(1).max(8),
  timezone: z.string().trim().min(2),
  default_tax_rate: z.string().trim(),
  invoice_prefix: z.string().trim().min(1).max(16),
  default_low_stock_threshold: z.coerce.number().int().min(0),
  invoice_footer_note: z.string().trim().optional(),
});

type SettingsFormValues = z.infer<typeof settingsSchema>;

export function SettingsPage() {
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["settings"],
    queryFn: settingsApi.get,
  });

  const form = useForm<SettingsFormValues>({
    resolver: zodResolver(settingsSchema),
  });

  useEffect(() => {
    if (data) {
      form.reset({
        business_name: data.business_name,
        business_email: data.business_email ?? "",
        business_phone: data.business_phone ?? "",
        business_address: data.business_address ?? "",
        tax_id: data.tax_id ?? "",
        currency_code: data.currency_code,
        currency_symbol: data.currency_symbol,
        timezone: data.timezone,
        default_tax_rate: data.default_tax_rate,
        invoice_prefix: data.invoice_prefix,
        default_low_stock_threshold: data.default_low_stock_threshold,
        invoice_footer_note: data.invoice_footer_note ?? "",
      });
    }
  }, [data, form]);

  const mutation = useMutation({
    mutationFn: (values: SettingsFormValues) =>
      settingsApi.update({
        business_name: values.business_name,
        business_email: values.business_email || undefined,
        business_phone: values.business_phone || undefined,
        business_address: values.business_address || undefined,
        tax_id: values.tax_id || undefined,
        currency_code: values.currency_code,
        currency_symbol: values.currency_symbol,
        timezone: values.timezone,
        default_tax_rate: values.default_tax_rate,
        invoice_prefix: values.invoice_prefix,
        default_low_stock_threshold: values.default_low_stock_threshold,
        invoice_footer_note: values.invoice_footer_note || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      showSuccess("Business configuration has been updated.");
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Business Settings"
        description="Configure company profile, currency, tax rate, and invoice numbering."
      />

      {isLoading && <TableSkeleton rows={6} />}
      {isError && (
        <ErrorState
          title="Unable to load settings"
          message={extractErrorMessage(error)}
          onRetry={() => refetch()}
        />
      )}

      {data && (
        <form
          onSubmit={form.handleSubmit((v) => mutation.mutate(v))}
          className="space-y-6"
        >
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Business Identity</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label htmlFor="business_name">Business Name</Label>
                <Input id="business_name" {...form.register("business_name")} />
                {form.formState.errors.business_name && (
                  <p className="mt-1 text-xs text-rose-600">
                    {form.formState.errors.business_name.message}
                  </p>
                )}
              </div>
              <div>
                <Label htmlFor="business_email">Business Email</Label>
                <Input
                  id="business_email"
                  type="email"
                  {...form.register("business_email")}
                />
                {form.formState.errors.business_email && (
                  <p className="mt-1 text-xs text-rose-600">
                    {form.formState.errors.business_email.message}
                  </p>
                )}
              </div>
              <div>
                <Label htmlFor="business_phone">Phone</Label>
                <Input id="business_phone" {...form.register("business_phone")} />
              </div>
              <div>
                <Label htmlFor="tax_id">Tax / VAT ID</Label>
                <Input id="tax_id" {...form.register("tax_id")} />
              </div>
              <div className="sm:col-span-2">
                <Label htmlFor="business_address">Address</Label>
                <Input
                  id="business_address"
                  {...form.register("business_address")}
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Localization, Inventory & Invoicing
              </CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <div>
                <Label htmlFor="currency_code">Currency Code</Label>
                <Input id="currency_code" {...form.register("currency_code")} />
              </div>
              <div>
                <Label htmlFor="currency_symbol">Currency Symbol</Label>
                <Input
                  id="currency_symbol"
                  {...form.register("currency_symbol")}
                />
              </div>
              <div>
                <Label htmlFor="timezone">Timezone</Label>
                <Input id="timezone" {...form.register("timezone")} />
              </div>
              <div>
                <Label htmlFor="default_tax_rate">Default Tax Rate (%)</Label>
                <Input
                  id="default_tax_rate"
                  {...form.register("default_tax_rate")}
                />
              </div>
              <div>
                <Label htmlFor="invoice_prefix">Invoice Prefix</Label>
                <Input id="invoice_prefix" {...form.register("invoice_prefix")} />
              </div>
              <div>
                <Label htmlFor="default_low_stock_threshold">
                  Default Low-Stock Threshold
                </Label>
                <Input
                  id="default_low_stock_threshold"
                  type="number"
                  min={0}
                  {...form.register("default_low_stock_threshold")}
                />
              </div>
              <div className="sm:col-span-3">
                <Label htmlFor="invoice_footer_note">Invoice Footer Note</Label>
                <Input
                  id="invoice_footer_note"
                  {...form.register("invoice_footer_note")}
                />
              </div>
              <div className="sm:col-span-3 text-xs text-slate-500">
                Next invoice sequence number:{" "}
                <span className="font-mono font-medium text-slate-700">
                  {data.next_invoice_seq}
                </span>
              </div>
            </CardContent>
          </Card>

          <div className="flex justify-end">
            <Button type="submit" disabled={mutation.isPending}>
              <Save className="mr-1.5 h-4 w-4" />
              {mutation.isPending ? "Saving..." : "Save Settings"}
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
