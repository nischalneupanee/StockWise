import { describe, it, expect, vi, beforeEach } from "vitest";
import axios from "axios";

import {
  getAccessToken,
  getCsrfTokenFromCookie,
  refreshSessionSingleFlight,
  setAccessToken,
} from "@/api/client";

describe("Single-flight session refresh & CSRF integration", () => {
  beforeEach(() => {
    setAccessToken(null);
    document.cookie = "stockwise_csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent refresh calls and sends X-CSRF-Token from cookie", async () => {
    document.cookie = "stockwise_csrf_token=csrf-abc-123; path=/";
    expect(getCsrfTokenFromCookie()).toBe("csrf-abc-123");

    const postSpy = vi.spyOn(axios, "post").mockResolvedValue({
      data: {
        access_token: "fresh-jwt-token",
        token_type: "bearer",
        expires_in: 900,
        user: {
          id: "u1",
          business_id: "b1",
          full_name: "Admin User",
          email: "admin@stockwise.np",
          role: "admin",
          is_active: true,
          is_initial_admin: true,
          created_at: "2026-09-01T00:00:00Z",
          updated_at: "2026-09-01T00:00:00Z",
        },
      },
    });

    const [first, second] = await Promise.all([
      refreshSessionSingleFlight(),
      refreshSessionSingleFlight(),
    ]);

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(postSpy).toHaveBeenCalledWith(
      expect.stringContaining("/auth/refresh"),
      {},
      expect.objectContaining({
        withCredentials: true,
        headers: { "X-CSRF-Token": "csrf-abc-123" },
      }),
    );
    expect(first?.access_token).toBe("fresh-jwt-token");
    expect(second?.access_token).toBe("fresh-jwt-token");
    expect(getAccessToken()).toBe("fresh-jwt-token");
  });
});
