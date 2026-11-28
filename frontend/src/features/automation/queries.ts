import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { automationsApi, type Rule } from '@/api/endpoints/automations'
import { qk } from '@/api/queryKeys'

export function useAutomations() {
  return useQuery({ queryKey: qk.automations, queryFn: automationsApi.list })
}

export function useAutomationMutations() {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.automations })
  return {
    create: useMutation({ mutationFn: (rule: Rule) => automationsApi.create(rule), onSuccess: invalidate }),
    approve: useMutation({
      mutationFn: ({ id, fingerprint }: { id: string; fingerprint: string }) =>
        automationsApi.approve(id, fingerprint),
      onSuccess: invalidate,
    }),
    transition: useMutation({
      mutationFn: ({ id, action }: { id: string; action: 'pause' | 'resume' | 'reject' }) =>
        automationsApi.transition(id, action),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => automationsApi.remove(id), onSuccess: invalidate }),
  }
}
