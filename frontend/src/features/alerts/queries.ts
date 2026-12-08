import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { notificationsApi } from '@/api/endpoints/notifications'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

/** The active home's alerts. The sidebar badge and the overview read the same cache. */
export function useNotifications() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.notifications(householdId),
    queryFn: () => notificationsApi.list(householdId),
    refetchInterval: 120_000,
  })
}

export function useNotificationMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.notifications(householdId) })
  return {
    scan: useMutation({ mutationFn: () => notificationsApi.scan(householdId), onSuccess: invalidate }),
    markRead: useMutation({
      mutationFn: (id: string) => notificationsApi.markRead(id, householdId),
      onSuccess: invalidate,
    }),
  }
}
