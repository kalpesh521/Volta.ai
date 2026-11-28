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
  created_at: string
}

export const notificationsApi = {
  list: () => request<Notification[]>('/assistant/notifications'),
  scan: () => request<Notification[]>('/assistant/notifications/scan', { method: 'POST' }),
  markRead: (id: string) => request<Notification>(`/assistant/notifications/${id}/read`, { method: 'POST' }),
}
