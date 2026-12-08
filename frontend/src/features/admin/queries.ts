import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { adminApi } from '@/api/endpoints/admin'
import { qk } from '@/api/queryKeys'

const STATS_KEY = ['admin', 'stats'] as const

export function usePlatform(enabled = true) {
  return useQuery({ queryKey: qk.admin.platform, queryFn: adminApi.platform, enabled, retry: false })
}

export function usePlatformStats() {
  return useQuery({ queryKey: STATS_KEY, queryFn: adminApi.stats, refetchInterval: 60_000 })
}

export function useReadiness() {
  return useQuery({ queryKey: qk.admin.ready, queryFn: adminApi.ready, refetchInterval: 30_000 })
}

export type FlagChange = { flag: string; enabled: boolean } | { flag: string; reset: true }

/** Switch a flag on or off, or remove its override (back to the environment baseline). */
export function useFlagChange() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (change: FlagChange) =>
      'reset' in change ? adminApi.resetFlag(change.flag) : adminApi.setFlag(change.flag, change.enabled),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.admin.platform }),
  })
}
