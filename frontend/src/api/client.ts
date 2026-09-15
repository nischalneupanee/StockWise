import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";

import type { ApiErrorPayload, TokenResponse } from "@/types";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

let accessTokenMemory: string | null = null;
let refreshSessionPromise: Promise<TokenResponse | null> | null = null;
let onUnrecoverableAuthFailure: (() => void) | null = null;

export function setAccessToken(token: string | null): void {
  accessTokenMemory = token;
}

export function getAccessToken(): string | null {
  return accessTokenMemory;
}

export function getCsrfTokenFromCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("stockwise_csrf_token="));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export function registerAuthFailureHandler(handler: () => void): void {
  onUnrecoverableAuthFailure = handler;
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
}

export function extractErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as ApiErrorPayload | undefined;
    if (data?.error?.message) {
      return data.error.message;
    }
    if (typeof data?.detail === "string") {
      return data.detail;
    }
    if (!error.response) {
      return "Network error: unable to reach the StockWise server.";
    }
    return `Request failed with status ${error.response.status}.`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "An unexpected error occurred.";
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessTokenMemory && config.headers) {
    config.headers.Authorization = `Bearer ${accessTokenMemory}`;
  }
  if (
    config.headers &&
    (config.url?.includes("/auth/refresh") || config.url?.includes("/auth/logout"))
  ) {
    const csrfToken = getCsrfTokenFromCookie();
    if (csrfToken) {
      config.headers["X-CSRF-Token"] = csrfToken;
    }
  }
  return config;
});

async function refreshSessionSingleFlight(): Promise<TokenResponse | null> {
  if (!refreshSessionPromise) {
    const csrfToken = getCsrfTokenFromCookie();
    refreshSessionPromise = axios
      .post<TokenResponse>(
        `${API_BASE_URL}/auth/refresh`,
        {},
        {
          withCredentials: true,
          headers: csrfToken ? { "X-CSRF-Token": csrfToken } : undefined,
        },
      )
      .then((res) => {
        setAccessToken(res.data.access_token);
        return res.data;
      })
      .catch(() => {
        setAccessToken(null);
        if (onUnrecoverableAuthFailure) {
          onUnrecoverableAuthFailure();
        }
        return null;
      })
      .finally(() => {
        refreshSessionPromise = null;
      });
  }
  return refreshSessionPromise;
}

async function refreshAccessTokenSingleFlight(): Promise<string | null> {
  const session = await refreshSessionSingleFlight();
  return session?.access_token ?? null;
}

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as RetryableConfig | undefined;
    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/auth/login") &&
      !originalRequest.url?.includes("/auth/refresh") &&
      !originalRequest.url?.includes("/auth/logout") &&
      !originalRequest.url?.includes("/auth/register-business")
    ) {
      originalRequest._retry = true;
      const newToken = await refreshAccessTokenSingleFlight();
      if (newToken && originalRequest.headers) {
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return apiClient(originalRequest);
      }
    }
    return Promise.reject(error);
  },
);

export { refreshAccessTokenSingleFlight, refreshSessionSingleFlight };
