import { useQueries, useQuery } from '@tanstack/react-query'
import { energyApi } from '@/api/endpoints/energy'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'
import { isoDate, lastNDays } from '@/lib/dates'

export function useLiveEnergy() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.live(householdId),
    queryFn: () => energyApi.live(householdId ?? undefined),
    staleTime: 60_000,
    refetchInterval: 60_000,
  })
}

export function useDailySummary(date = isoDate(new Date())) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.daily(householdId, date),
    queryFn: () => energyApi.daily(date, householdId ?? undefined),
  })
}

export function useHourly(date = isoDate(new Date())) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.hourly(householdId, date),
    queryFn: () => energyApi.hourly(date, householdId ?? undefined),
  })
}

export function useWeekGeneration(days = 7) {
  const householdId = useHousehold()
  return useQueries({
    queries: lastNDays(days).map((date) => ({
      queryKey: qk.energy.daily(householdId, date),
      queryFn: () => energyApi.daily(date, householdId ?? undefined),
      staleTime: 5 * 60_000,
    })),
    combine: (results) => ({
      days: results.map((result, i) => ({ date: lastNDays(days)[i]!, summary: result.data ?? null })),
      isPending: results.some((result) => result.isPending),
      isError: results.every((result) => result.isError),
    }),
  })
}

export function useEnergyProfile() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.profile(householdId),
    queryFn: () => energyApi.profile(householdId ?? undefined),
    staleTime: 10 * 60_000,
  })
}
