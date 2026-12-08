import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { recommendationHistoryApi } from '@/api/endpoints/recommendationHistory'
import { useHousehold } from '@/features/household/useHousehold'

export const HISTORY_DAYS = 30
export const SNOOZE_HOURS = 4

/** Under ['recommendations', home], so every recommendation action of this home refreshes it too. */
export const historyKey = (householdId: string | null) => ['recommendations', householdId, 'history'] as const

export function useRecommendationHistory() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: historyKey(householdId),
    queryFn: () => recommendationHistoryApi.history(householdId, HISTORY_DAYS),
  })
}

/** "Remind me later": hidden from the open list for SNOOZE_HOURS, then it comes back by itself. */
export function useSnoozeRecommendation() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  return useMutation({
    mutationFn: (id: string) => recommendationHistoryApi.snooze(id, householdId, SNOOZE_HOURS),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['recommendations', householdId] }),
  })
}
