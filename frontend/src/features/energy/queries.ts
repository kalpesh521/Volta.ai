import { useQueries, useQuery } from '@tanstack/react-query'
import { energyApi } from '@/api/endpoints/energy'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'
import { DEFAULT_HOME_TIMEZONE, isoDateInZone, lastNDaysInZone } from '@/lib/dates'
import type { QueryStatus } from './weekSeries'

export function useLiveEnergy() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.live(householdId),
    queryFn: () => energyApi.live(householdId ?? undefined),
    staleTime: 60_000,
    refetchInterval: 60_000,
  })
}

/** IANA zone of the active home's calendar day (from the live tick, else Asia/Kolkata). */
export function useHomeTimeZone() {
  const { data } = useLiveEnergy()
  return data?.location?.timezone || DEFAULT_HOME_TIMEZONE
}

/** Today's YYYY-MM-DD in the active home's zone. */
export function useHomeToday() {
  return isoDateInZone(new Date(), useHomeTimeZone())
}

const TODAY_REFRESH_MS = 5 * 60_000

export function useDailySummary(date?: string) {
  const householdId = useHousehold()
  const today = useHomeToday()
  const day = date ?? today
  return useQuery({
    queryKey: qk.energy.daily(householdId, day),
    queryFn: () => energyApi.daily(day, householdId ?? undefined),
    // Today keeps growing; past days only change if late readings arrive.
    refetchInterval: day === today ? TODAY_REFRESH_MS : false,
  })
}

export function useHourly(date?: string) {
  const householdId = useHousehold()
  const today = useHomeToday()
  const day = date ?? today
  return useQuery({
    queryKey: qk.energy.hourly(householdId, day),
    queryFn: () => energyApi.hourly(day, householdId ?? undefined),
  })
}

/** One daily summary per local day for the last `days` days of the active home, oldest first. */
export function useWeekGeneration(days = 7) {
  const householdId = useHousehold()
  const timeZone = useHomeTimeZone()
  const dates = lastNDaysInZone(days, timeZone)
  const today = dates.at(-1)!
  return useQueries({
    queries: dates.map((date) => ({
      queryKey: qk.energy.daily(householdId, date),
      queryFn: () => energyApi.daily(date, householdId ?? undefined),
      staleTime: date === today ? 60_000 : 5 * 60_000,
      refetchInterval: date === today ? TODAY_REFRESH_MS : (false as const),
    })),
    combine: (results) => ({
      today,
      days: results.map((result, i) => ({
        date: dates[i]!,
        summary: result.data ?? null,
        status: result.status as QueryStatus,
        error: result.error,
      })),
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
