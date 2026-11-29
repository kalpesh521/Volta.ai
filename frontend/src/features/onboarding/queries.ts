import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  onboardingApi,
  type ApplianceIn,
  type BatteryStepIn,
  type GridStepIn,
  type Home,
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

export function useHomes(enabled = true) {
  return useQuery({
    queryKey: qk.onboarding.homes,
    queryFn: onboardingApi.homes,
    staleTime: 5 * 60_000,
    enabled,
  })
}

/** Summaries for several homes (capacity for the switcher rows); cached under each home's own key. */
export function useHomeSummaries(homes: readonly Home[], enabled: (home: Home) => boolean = () => true) {
  return useQueries({
    queries: homes.map((home) => ({
      queryKey: qk.onboarding.summary(home.household_id),
      queryFn: () => onboardingApi.summary(home.household_id),
      enabled: enabled(home),
      retry: false,
      staleTime: 5 * 60_000,
    })),
  })
}

export function useHomeMutations() {
  const queryClient = useQueryClient()
  return {
    createHome: useMutation({
      mutationFn: (body: SystemStepIn) => onboardingApi.createHome(body),
      // Await the refetch so the home list already contains the new home when it is selected.
      onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.onboarding.homes }),
    }),
    setPrimary: useMutation({
      mutationFn: (householdId: string) => onboardingApi.setPrimaryHome(householdId),
      onSuccess: async (list) => {
        queryClient.setQueryData(qk.onboarding.homes, list)
        // Status/summary carry is_primary; token-only (null-scoped) energy reads now hit another home.
        await queryClient.invalidateQueries({ queryKey: ['onboarding'] })
        await queryClient.invalidateQueries({ queryKey: qk.energy.all(null) })
      },
    }),
  }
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
