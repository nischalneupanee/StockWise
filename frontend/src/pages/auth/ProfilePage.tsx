import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { authApi } from "@/api/auth";
import { extractErrorMessage } from "@/api/client";
import { PageHeader } from "@/components/shared/PageHeader";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/hooks/useAuth";

const profileSchema = z.object({
  full_name: z.string().min(2, "Full name must be at least 2 characters."),
  phone: z.string().optional(),
});

const passwordSchema = z
  .object({
    current_password: z.string().min(1, "Current password is required."),
    new_password: z.string().min(8, "Minimum 8 characters."),
    new_password_confirmation: z.string().min(8, "Confirm your new password."),
  })
  .refine((d) => d.new_password === d.new_password_confirmation, {
    message: "Passwords do not match.",
    path: ["new_password_confirmation"],
  });

export function ProfilePage() {
  const { user, refreshUser, logout } = useAuth();
  const { showSuccess, showError } = useToast();
  const navigate = useNavigate();

  const profileForm = useForm<z.infer<typeof profileSchema>>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      full_name: user?.full_name ?? "",
      phone: user?.phone ?? "",
    },
  });

  const passwordForm = useForm<z.infer<typeof passwordSchema>>({
    resolver: zodResolver(passwordSchema),
  });

  const onUpdateProfile = async (values: z.infer<typeof profileSchema>) => {
    try {
      await authApi.updateMe(values);
      await refreshUser();
      showSuccess("Profile updated.");
    } catch (err) {
      showError(extractErrorMessage(err));
    }
  };

  const onChangePassword = async (values: z.infer<typeof passwordSchema>) => {
    try {
      const res = await authApi.changePassword(values);
      showSuccess(res.message);
      await logout();
      navigate("/login", { replace: true });
    } catch (err) {
      showError(extractErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="My Profile"
        description="Manage your account details and password."
      />
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile Details</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={profileForm.handleSubmit(onUpdateProfile)}
              className="space-y-4"
            >
              <div className="space-y-1.5">
                <Label>Email</Label>
                <Input value={user?.email ?? ""} disabled />
              </div>
              <div className="space-y-1.5">
                <Label>Role</Label>
                <Input value={user?.role ?? ""} disabled className="capitalize" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="full_name">Full Name</Label>
                <Input id="full_name" {...profileForm.register("full_name")} />
                {profileForm.formState.errors.full_name && (
                  <p className="text-xs text-rose-600">
                    {profileForm.formState.errors.full_name.message}
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="phone">Phone</Label>
                <Input id="phone" {...profileForm.register("phone")} />
              </div>
              <Button
                type="submit"
                disabled={profileForm.formState.isSubmitting}
              >
                Save Profile
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Change Password</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={passwordForm.handleSubmit(onChangePassword)}
              className="space-y-4"
            >
              <div className="space-y-1.5">
                <Label htmlFor="cur_pw">Current Password</Label>
                <Input
                  id="cur_pw"
                  type="password"
                  {...passwordForm.register("current_password")}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="new_pw">New Password</Label>
                <Input
                  id="new_pw"
                  type="password"
                  {...passwordForm.register("new_password")}
                />
                {passwordForm.formState.errors.new_password && (
                  <p className="text-xs text-rose-600">
                    {passwordForm.formState.errors.new_password.message}
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="conf_pw">Confirm New Password</Label>
                <Input
                  id="conf_pw"
                  type="password"
                  {...passwordForm.register("new_password_confirmation")}
                />
                {passwordForm.formState.errors.new_password_confirmation && (
                  <p className="text-xs text-rose-600">
                    {passwordForm.formState.errors.new_password_confirmation.message}
                  </p>
                )}
              </div>
              <Button
                type="submit"
                variant="destructive"
                disabled={passwordForm.formState.isSubmitting}
              >
                Change Password
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
