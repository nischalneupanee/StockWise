import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";

import { authApi } from "@/api/auth";
import { extractErrorMessage } from "@/api/client";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const registerSchema = z
  .object({
    business_name: z.string().min(2, "Business name is required."),
    business_email: z.string().email("Invalid business email.").optional().or(z.literal("")),
    business_phone: z.string().optional(),
    business_address: z.string().optional(),
    admin_full_name: z.string().min(2, "Administrator name is required."),
    admin_email: z.string().email("Valid administrator email is required."),
    password: z.string().min(8, "Password must be at least 8 characters."),
    password_confirmation: z.string().min(8, "Confirm your password."),
  })
  .refine((d) => d.password === d.password_confirmation, {
    message: "Passwords do not match.",
    path: ["password_confirmation"],
  });

type RegisterFormValues = z.infer<typeof registerSchema>;

export function RegisterBusinessPage() {
  const { showSuccess, showError } = useToast();
  const navigate = useNavigate();

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (values: RegisterFormValues) => {
    try {
      await authApi.registerBusiness({
        ...values,
        business_email: values.business_email || undefined,
      });
      showSuccess("Business registered successfully. Please sign in.");
      navigate("/login", { replace: true });
    } catch (err) {
      showError(extractErrorMessage(err));
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
      <Card className="w-full max-w-lg">
        <CardHeader>
          <CardTitle>Initial Business Registration</CardTitle>
          <CardDescription>
            One-time setup for your StockWise business and administrator account.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="business_name">Business Name</Label>
                <Input id="business_name" {...register("business_name")} />
                {errors.business_name && (
                  <p className="text-xs text-rose-600">{errors.business_name.message}</p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="business_email">Business Email (Optional)</Label>
                <Input id="business_email" type="email" {...register("business_email")} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="business_phone">Business Phone (Optional)</Label>
                <Input id="business_phone" {...register("business_phone")} />
              </div>
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="business_address">Address (Optional)</Label>
                <Input id="business_address" {...register("business_address")} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="admin_full_name">Admin Full Name</Label>
                <Input id="admin_full_name" {...register("admin_full_name")} />
                {errors.admin_full_name && (
                  <p className="text-xs text-rose-600">
                    {errors.admin_full_name.message}
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="admin_email">Admin Email</Label>
                <Input id="admin_email" type="email" {...register("admin_email")} />
                {errors.admin_email && (
                  <p className="text-xs text-rose-600">{errors.admin_email.message}</p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="reg_password">Password</Label>
                <Input id="reg_password" type="password" {...register("password")} />
                {errors.password && (
                  <p className="text-xs text-rose-600">{errors.password.message}</p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="reg_confirm">Confirm Password</Label>
                <Input
                  id="reg_confirm"
                  type="password"
                  {...register("password_confirmation")}
                />
                {errors.password_confirmation && (
                  <p className="text-xs text-rose-600">
                    {errors.password_confirmation.message}
                  </p>
                )}
              </div>
            </div>
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Registering..." : "Register Business"}
            </Button>
          </form>
          <div className="mt-4 text-center text-xs text-muted-foreground">
            Already registered?{" "}
            <Link to="/login" className="text-primary hover:underline">
              Back to sign in
            </Link>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
