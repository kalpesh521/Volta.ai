import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { assistantApi } from '@/api/endpoints/assistant'
import { authApi } from '@/api/endpoints/auth'
import { qk } from '@/api/queryKeys'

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

export function useMemory() {
  return useQuery({ queryKey: qk.memory, queryFn: assistantApi.memory })
}

export function useMemoryMutations() {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.memory })
  return {
    remove: useMutation({ mutationFn: (id: string) => assistantApi.deleteMemory(id), onSuccess: invalidate }),
    clear: useMutation({ mutationFn: assistantApi.clearMemory, onSuccess: invalidate }),
    clearHistory: useMutation({
      mutationFn: assistantApi.deleteAllConversations,
      onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.conversations }),
    }),
  }
}
