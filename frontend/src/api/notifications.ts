import { apiClient } from "@/api/client";
import type {
  NotificationEventType,
  NotificationItem,
  PaginatedResponse,
} from "@/types";

export interface NotificationListParams {
  is_read?: boolean;
  event_type?: NotificationEventType;
  include_archived?: boolean;
  page?: number;
  page_size?: number;
}

export const notificationsApi = {
  list: async (
    params?: NotificationListParams,
  ): Promise<PaginatedResponse<NotificationItem>> => {
    const res = await apiClient.get<PaginatedResponse<NotificationItem>>(
      "/notifications",
      { params },
    );
    return res.data;
  },

  unreadCount: async (): Promise<{ unread_count: number }> => {
    const res = await apiClient.get<{ unread_count: number }>(
      "/notifications/unread-count",
    );
    return res.data;
  },

  get: async (id: string): Promise<NotificationItem> => {
    const res = await apiClient.get<NotificationItem>(`/notifications/${id}`);
    return res.data;
  },

  markRead: async (id: string): Promise<NotificationItem> => {
    const res = await apiClient.post<NotificationItem>(
      `/notifications/${id}/read`,
      {},
    );
    return res.data;
  },

  markAllRead: async (): Promise<{ marked_count: number }> => {
    const res = await apiClient.post<{ marked_count: number }>(
      "/notifications/read-all",
      {},
    );
    return res.data;
  },

  archive: async (id: string): Promise<NotificationItem> => {
    const res = await apiClient.delete<NotificationItem>(
      `/notifications/${id}`,
    );
    return res.data;
  },

  reconcile: async (): Promise<{
    scanned_count: number;
    notifications_created: number;
  }> => {
    const res = await apiClient.post<{
      scanned_count: number;
      notifications_created: number;
    }>("/notifications/reconcile", {});
    return res.data;
  },
};

