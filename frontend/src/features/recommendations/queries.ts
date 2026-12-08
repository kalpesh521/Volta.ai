import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { recommendationsApi, type RecommendationAction } from '@/api/endpoints/recommendations'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

/** The active home's live recommendations (expired and dismissed ones hidden). */
export function useRecommendations() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.recommendations(householdId),
    queryFn: () => recommendationsApi.list(householdId),
    select: (data) => data.items.filter((item) => !item.expired && item.status !== 'dismissed'),
  })
}

export function useRecommendationAction() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: RecommendationAction }) =>
      recommendationsApi.mark(id, action, householdId),
    // Every status list of this home (the key's third element is the status filter).
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['recommendations', householdId] }),
  })
}
