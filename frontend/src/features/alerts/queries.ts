import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { notificationsApi } from '@/api/endpoints/notifications'
import { qk } from '@/api/queryKeys'

export function useNotifications() {
  return useQuery({ queryKey: qk.notifications, queryFn: notificationsApi.list, refetchInterval: 120_000 })
}

export function useNotificationMutations() {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.notifications })
  return {
    scan: useMutation({ mutationFn: notificationsApi.scan, onSuccess: invalidate }),
    markRead: useMutation({
      mutationFn: (id: string) => notificationsApi.markRead(id),
      onSuccess: invalidate,
    }),
  }
}
