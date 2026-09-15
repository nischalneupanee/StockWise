import { describe, it, expect, vi, beforeEach } from "vitest";
import axios from "axios";

import {
  getAccessToken,
  refreshSessionSingleFlight,
  setAccessToken,
} from "@/api/client";

describe("Single-flight session refresh", () => {
  beforeEach(() => {
    setAccessToken(null);
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent refresh calls into a single HTTP request", async () => {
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
    expect(first?.access_token).toBe("fresh-jwt-token");
    expect(second?.access_token).toBe("fresh-jwt-token");
    expect(getAccessToken()).toBe("fresh-jwt-token");
  });
});
