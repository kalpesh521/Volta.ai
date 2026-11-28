import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { adminApi } from '@/api/endpoints/admin'
import { qk } from '@/api/queryKeys'

export function usePlatform(enabled = true) {
  return useQuery({ queryKey: qk.admin.platform, queryFn: adminApi.platform, enabled, retry: false })
}

export function useReadiness() {
  return useQuery({ queryKey: qk.admin.ready, queryFn: adminApi.ready, refetchInterval: 30_000 })
}

export function useSetFlag() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ flag, enabled }: { flag: string; enabled: boolean }) => adminApi.setFlag(flag, enabled),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.admin.platform }),
  })
}
