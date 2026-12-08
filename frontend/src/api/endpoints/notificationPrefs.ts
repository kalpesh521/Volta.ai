import { request } from '../http'
import type { Notification } from './notifications'

/** A notification with its alert/update split (sent by the backend since the split). */
export type FeedNotification = Notification & { category: NonNullable<Notification['category']> }
export type FeedCategory = FeedNotification['category']

export type NotificationSummary = { unread_alerts: number; unread_updates: number }

export type PreferenceCategory = 'grid' | 'system_health' | 'automation' | 'updates'
export type ChannelChoice = { in_app: boolean; email: boolean }
export type QuietHours = { start: string; end: string }

export type NotificationPreferences = {
  categories: ({ key: PreferenceCategory; label: string; description: string } & ChannelChoice)[]
  quiet_hours: QuietHours | null
  timezone: string
  critical_always_on: boolean
  critical_note: string
}

export type NotificationPreferencesUpdate = {
  categories?: Partial<Record<PreferenceCategory, ChannelChoice>>
  /** null turns quiet hours off; leaving it out keeps them. */
  quiet_hours?: QuietHours | null
}

export const FEED_PAGE_SIZE = 50

export const alertFeedApi = {
  page: (householdId: string | null, category: FeedCategory, before?: string) =>
    request<FeedNotification[]>('/assistant/notifications', {
      query: { household_id: householdId, category, before, limit: FEED_PAGE_SIZE },
    }),
  summary: (householdId: string | null) =>
    request<NotificationSummary>('/assistant/notifications/summary', { query: { household_id: householdId } }),
  readAll: (householdId: string | null, category?: FeedCategory) =>
    request<{ updated: number }>('/assistant/notifications/read-all', {
      method: 'POST',
      query: { household_id: householdId, category },
    }),
}

export const notificationPrefsApi = {
  get: () => request<NotificationPreferences>('/auth/me/notification-preferences'),
  update: (body: NotificationPreferencesUpdate) =>
    request<NotificationPreferences>('/auth/me/notification-preferences', { method: 'PUT', body }),
}
