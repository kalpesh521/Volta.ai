import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { recommendationsApi } from '@/api/endpoints/recommendations'
import { qk } from '@/api/queryKeys'

export function useRecommendations() {
  return useQuery({
    queryKey: qk.recommendations(),
    queryFn: () => recommendationsApi.list(),
    select: (data) => data.items.filter((item) => !item.expired && item.status !== 'dismissed'),
  })
}

export function useRecommendationAction() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'seen' | 'dismiss' | 'acted' }) =>
      recommendationsApi.mark(id, action),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['recommendations'] }),
  })
}
