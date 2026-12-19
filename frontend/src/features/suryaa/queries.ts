import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { assistantApi } from '@/api/endpoints/assistant'
import { ApiError } from '@/api/errors'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

export const isHistoryDisabled = (error: unknown) => error instanceof ApiError && error.code === 'history_disabled'

/** The active home's stored conversations (the server filters by home, so a busy home cannot crowd out another). */
export function useConversations() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.conversationsFor(householdId),
    queryFn: () => assistantApi.conversationsForHome(householdId),
    retry: (count, error) => !isHistoryDisabled(error) && count < 1,
  })
}

export function useDeleteConversation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => assistantApi.deleteConversation(id),
    // Prefix match: refreshes every home's list and the unscoped one.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.conversations }),
  })
}
