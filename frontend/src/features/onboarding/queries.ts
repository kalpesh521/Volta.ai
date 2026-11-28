import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  onboardingApi,
  type ApplianceIn,
  type BatteryStepIn,
  type GridStepIn,
  type SystemStepIn,
} from '@/api/endpoints/onboarding'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

export function useOnboardingStatus(enabled = true) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.onboarding.status(householdId),
    queryFn: () => onboardingApi.status(householdId ?? undefined),
    enabled,
    staleTime: 60_000,
  })
}

export function useOnboardingSummary(enabled = true) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.onboarding.summary(householdId),
    queryFn: () => onboardingApi.summary(householdId ?? undefined),
    enabled,
    retry: false,
  })
}

export function useHomes() {
  return useQuery({ queryKey: qk.onboarding.homes, queryFn: onboardingApi.homes, staleTime: 5 * 60_000 })
}

export function useOnboardingMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold() ?? undefined
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['onboarding'] })
  return {
    saveSystem: useMutation({
      mutationFn: (body: SystemStepIn) => onboardingApi.saveSystem(body, householdId),
      onSuccess: invalidate,
    }),
    saveBattery: useMutation({
      mutationFn: (body: BatteryStepIn) => onboardingApi.saveBattery(body, householdId),
      onSuccess: invalidate,
    }),
    saveGrid: useMutation({
      mutationFn: (body: GridStepIn) => onboardingApi.saveGrid(body, householdId),
      onSuccess: invalidate,
    }),
    saveAppliances: useMutation({
      mutationFn: (items: ApplianceIn[]) => onboardingApi.saveAppliances(items, householdId),
      onSuccess: invalidate,
    }),
    complete: useMutation({
      mutationFn: () => onboardingApi.complete(householdId),
      onSuccess: async () => {
        await invalidate()
        await queryClient.invalidateQueries({ queryKey: ['energy'] })
      },
    }),
  }
}
