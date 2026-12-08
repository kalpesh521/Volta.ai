import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  FEED_PAGE_SIZE,
  alertFeedApi,
  notificationPrefsApi,
  type FeedCategory,
  type NotificationPreferencesUpdate,
} from '@/api/endpoints/notificationPrefs'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

const PREFS_KEY = ['auth', 'notification-preferences'] as const
// Under the shared notifications prefix, so "Check now" / "Mark as read" (which invalidate it) refresh these too.
const feedKey = (h: string | null, category: FeedCategory) => [...qk.notifications(h), 'feed', category] as const
const summaryKey = (h: string | null) => [...qk.notifications(h), 'summary'] as const

/** One category of the active home's notifications, newest first, 50 at a time. */
export function useAlertFeed(category: FeedCategory) {
  const householdId = useHousehold()
  return useInfiniteQuery({
    queryKey: feedKey(householdId, category),
    queryFn: ({ pageParam }) => alertFeedApi.page(householdId, category, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => (last.length < FEED_PAGE_SIZE ? undefined : last.at(-1)?.created_at),
    refetchInterval: 120_000,
  })
}

/** Unread alert and update counts of the active home (alerts only are "active alerts"). */
export function useNotificationSummary() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: summaryKey(householdId),
    queryFn: () => alertFeedApi.summary(householdId),
    refetchInterval: 120_000,
  })
}

export function useMarkAllRead() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  return useMutation({
    mutationFn: (category: FeedCategory) => alertFeedApi.readAll(householdId, category),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.notifications(householdId) }),
  })
}

export function useNotificationPreferences() {
  return useQuery({ queryKey: PREFS_KEY, queryFn: notificationPrefsApi.get })
}

export function useUpdateNotificationPreferences() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: NotificationPreferencesUpdate) => notificationPrefsApi.update(body),
    onSuccess: (data) => queryClient.setQueryData(PREFS_KEY, data),
  })
}
