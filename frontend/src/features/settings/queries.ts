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

/** The caller's "Save my Suryaa chats" switch (account-wide, not per home). */
export function useHistorySettings() {
  return useQuery({ queryKey: qk.historySettings, queryFn: assistantApi.historySettings })
}

export function useUpdateHistorySettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (saveChats: boolean) => assistantApi.setHistorySettings(saveChats),
    onSuccess: (data) => {
      queryClient.setQueryData(qk.historySettings, data)
      // The lists carry `save_chats` too; the settings key is excluded so the fresh copy just set is kept.
      return queryClient.invalidateQueries({
        queryKey: qk.conversations,
        predicate: (query) => query.queryKey[2] !== qk.historySettings[2],
      })
    },
  })
}
