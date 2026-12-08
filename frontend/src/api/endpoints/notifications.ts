import { request } from '../http'

export type Notification = {
  id: string
  kind: string
  priority: 'critical' | 'warning' | 'info'
  title: string
  body: string
  ref_id: string | null
  read: boolean
  channels: string[]
  /** `alert` needs attention; `update` is a daily summary or insight. */
  category?: 'alert' | 'update'
  created_at: string
}

/** Alerts belong to one home: `householdId` picks it, null/omitted = the caller's primary home. */
export const notificationsApi = {
  list: (householdId?: string | null) =>
    request<Notification[]>('/assistant/notifications', { query: { household_id: householdId } }),
  scan: (householdId?: string | null) =>
    request<Notification[]>('/assistant/notifications/scan', {
      method: 'POST',
      query: { household_id: householdId },
    }),
  markRead: (id: string, householdId?: string | null) =>
    request<Notification>(`/assistant/notifications/${id}/read`, {
      method: 'POST',
      query: { household_id: householdId },
    }),
}
