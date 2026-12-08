import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { automationSettingsApi, type AutomationSettings } from '@/api/endpoints/automationSettings'
import { useHousehold } from '@/features/household/useHousehold'

export const automationSettingsKey = (householdId: string | null) => ['automation-settings', householdId] as const

/** Is automation paused for the active home (server state, survives reloads). */
export function useAutomationSettings() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: automationSettingsKey(householdId),
    queryFn: () => automationSettingsApi.get(householdId),
  })
}

/** Optimistic value shown while a pause/resume is in flight. */
export function optimisticSettings(
  previous: AutomationSettings | undefined,
  paused: boolean,
  householdId: string | null,
  now = new Date(),
): AutomationSettings {
  return {
    household_id: previous?.household_id ?? householdId ?? '',
    paused,
    paused_at: paused ? (previous?.paused ? previous.paused_at : now.toISOString()) : null,
    paused_by: paused ? (previous?.paused_by ?? null) : null,
    cancelled_confirmations: 0,
  }
}

/** Pause or resume the active home. Optimistic, rolled back if the server refuses. */
export function useSetAutomationPaused() {
  const householdId = useHousehold()
  const queryClient = useQueryClient()
  const key = automationSettingsKey(householdId)
  return useMutation({
    mutationFn: (paused: boolean) => automationSettingsApi.setPaused(paused, householdId),
    onMutate: async (paused: boolean) => {
      await queryClient.cancelQueries({ queryKey: key })
      const previous = queryClient.getQueryData<AutomationSettings>(key)
      queryClient.setQueryData<AutomationSettings>(key, optimisticSettings(previous, paused, householdId))
      return { previous }
    },
    onError: (_error, _paused, context) => {
      queryClient.setQueryData(key, context?.previous)
    },
    onSuccess: (settings) => {
      queryClient.setQueryData(key, settings)
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: key }),
  })
}
