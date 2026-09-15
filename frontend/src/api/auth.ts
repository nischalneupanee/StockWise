import { apiClient } from "@/api/client";
import type { TokenResponse, UserProfile } from "@/types";

export interface BusinessRegisterPayload {
  business_name: string;
  business_email?: string;
  business_phone?: string;
  business_address?: string;
  admin_full_name: string;
  admin_email: string;
  password: string;
  password_confirmation: string;
}

export const authApi = {
  registerBusiness: async (payload: BusinessRegisterPayload) => {
    const res = await apiClient.post("/auth/register-business", payload);
    return res.data;
  },

  login: async (email: string, password: string): Promise<TokenResponse> => {
    const res = await apiClient.post<TokenResponse>("/auth/login", {
      email,
      password,
    });
    return res.data;
  },

  refresh: async (): Promise<TokenResponse> => {
    const res = await apiClient.post<TokenResponse>("/auth/refresh", {});
    return res.data;
  },

  logout: async (): Promise<void> => {
    await apiClient.post("/auth/logout", {});
  },

  getMe: async (): Promise<UserProfile> => {
    const res = await apiClient.get<UserProfile>("/auth/me");
    return res.data;
  },

  updateMe: async (payload: {
    full_name?: string;
    phone?: string;
  }): Promise<UserProfile> => {
    const res = await apiClient.patch<UserProfile>("/auth/me", payload);
    return res.data;
  },

  changePassword: async (payload: {
    current_password: string;
    new_password: string;
    new_password_confirmation: string;
  }): Promise<{ message: string }> => {
    const res = await apiClient.post<{ message: string }>(
      "/auth/change-password",
      payload,
    );
    return res.data;
  },

  forgotPassword: async (
    email: string,
  ): Promise<{ message: string; dev_reset_token?: string | null }> => {
    const res = await apiClient.post<{
      message: string;
      dev_reset_token?: string | null;
    }>("/auth/forgot-password", { email });
    return res.data;
  },

  resetPassword: async (payload: {
    token: string;
    new_password: string;
    new_password_confirmation: string;
  }): Promise<{ message: string }> => {
    const res = await apiClient.post<{ message: string }>(
      "/auth/reset-password",
      payload,
    );
    return res.data;
  },
};
