import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { NotificationBell } from "@/components/shared/NotificationBell";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { renderWithProviders } from "@/test/testUtils";
import { notificationsApi } from "@/api/notifications";

const mockCan = vi.fn();

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => ({
    can: mockCan,
  }),
}));

vi.mock("@/hooks/useBusinessSettings", () => ({
  useBusinessSettings: () => ({
    timezone: "Asia/Kathmandu",
  }),
}));

vi.mock("@/api/notifications", () => ({
  notificationsApi: {
    list: vi.fn(),
    unreadCount: vi.fn(),
    markRead: vi.fn(),
    markAllRead: vi.fn(),
    archive: vi.fn(),
    reconcile: vi.fn(),
  },
}));

describe("NotificationBell and NotificationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockCan.mockReturnValue(true);
    vi.mocked(notificationsApi.unreadCount).mockResolvedValue({ unread_count: 105 });
    vi.mocked(notificationsApi.list).mockResolvedValue({
      items: [
        {
          id: "n1",
          business_id: "b1",
          recipient_id: "u1",
          product_id: "p1",
          event_type: "LOW_STOCK",
          title: "Low stock alert: USB-C Charger",
          message: "USB-C Charger reached 5 pcs (threshold: 10).",
          product_name_snapshot: "USB-C Charger",
          sku_snapshot: "SW-001",
          previous_stock: 12,
          new_stock: 5,
          threshold_snapshot: 10,
          is_read: false,
          is_archived: false,
          email_status: "NOT_REQUIRED",
          created_at: "2026-09-15T10:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.mocked(notificationsApi.markAllRead).mockResolvedValue({ marked_count: 1 });
    vi.mocked(notificationsApi.markRead).mockResolvedValue({
      id: "n1",
      business_id: "b1",
      recipient_id: "u1",
      event_type: "LOW_STOCK",
      title: "Low stock alert: USB-C Charger",
      message: "USB-C Charger reached 5 pcs (threshold: 10).",
      is_read: true,
      is_archived: false,
      email_status: "NOT_REQUIRED",
      created_at: "2026-09-15T10:00:00Z",
    });
  });

  it("renders capped 99+ badge, opens dropdown, and hides for Staff", async () => {
    renderWithProviders(<NotificationBell />);

    expect(await screen.findByText("99+")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /notifications/i }));

    expect(await screen.findByText("Low stock alert: USB-C Charger")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /mark all read/i }));

    await waitFor(() => {
      expect(notificationsApi.markAllRead).toHaveBeenCalledTimes(1);
    });

    // Staff cannot see NotificationBell
    mockCan.mockReturnValue(false);
    const { container } = renderWithProviders(<NotificationBell />);
    expect(container.querySelector("button")).toBeNull();
  });

  it("renders NotificationsPage and marks an item as read", async () => {
    renderWithProviders(<NotificationsPage />);

    expect(await screen.findByText("Low stock alert: USB-C Charger")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByTitle("Mark as read"));

    await waitFor(() => {
      expect(notificationsApi.markRead).toHaveBeenCalledWith("n1");
    });
  });
});
