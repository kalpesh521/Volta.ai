import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { automationsApi, type AutomationTransition, type Rule } from '@/api/endpoints/automations'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

/** The active home's automations. */
export function useAutomations() {
  const householdId = useHousehold()
  return useQuery({ queryKey: qk.automations(householdId), queryFn: () => automationsApi.list(householdId) })
}

export function useAutomationMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: qk.automations(householdId) })
  return {
    create: useMutation({
      mutationFn: (rule: Rule) => automationsApi.create(rule, householdId),
      onSuccess: invalidate,
    }),
    approve: useMutation({
      mutationFn: ({ id, fingerprint }: { id: string; fingerprint: string }) =>
        automationsApi.approve(id, fingerprint, householdId),
      onSuccess: invalidate,
    }),
    transition: useMutation({
      mutationFn: ({ id, action }: { id: string; action: AutomationTransition }) =>
        automationsApi.transition(id, action, householdId),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => automationsApi.remove(id, householdId),
      onSuccess: invalidate,
    }),
  }
}
