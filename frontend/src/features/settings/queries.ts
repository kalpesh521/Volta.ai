import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { assistantApi } from '@/api/endpoints/assistant'
import { authApi } from '@/api/endpoints/auth'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

export function useEmailPreferences() {
  return useQuery({ queryKey: qk.emailPreferences, queryFn: authApi.emailPreferences })
}

export function useUpdateEmailPreferences() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (reports: boolean) => authApi.updateEmailPreferences(reports),
    onSuccess: (data) => queryClient.setQueryData(qk.emailPreferences, data),
  })
}

/** What Suryaa remembers about the active home (memory is stored per home). */
export function useMemory() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.memoryFor(householdId),
    queryFn: () => assistantApi.memory(householdId),
  })
}

export function useMemoryMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.memoryFor(householdId) })
  return {
    add: useMutation({
      mutationFn: (text: string) => assistantApi.addMemory(text, householdId),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, text }: { id: string; text: string }) =>
        assistantApi.updateMemory(id, text, householdId),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => assistantApi.deleteMemory(id, householdId),
      onSuccess: invalidate,
    }),
    clear: useMutation({ mutationFn: () => assistantApi.clearMemory(householdId), onSuccess: invalidate }),
    clearHistory: useMutation({
      mutationFn: assistantApi.deleteAllConversations,
      onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.conversations }),
    }),
  }
}
