import { useQuery } from '@tanstack/react-query'
import { energyApi, type DailySummary, type LiveEnergy } from '@/api/endpoints/energy'
import { ApiError } from '@/api/errors'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'
import { DEFAULT_HOME_TIMEZONE, isoDateInZone, lastNDaysInZone } from '@/lib/dates'
import { useLiveSocketStatus } from './liveSocketContext'
import type { DayInput, QueryStatus } from './weekSeries'

/** Shown wherever a brand-new home has nothing to show yet, instead of an error or an endless spinner. */
export const FIRST_READING_TITLE = 'Waiting for your system’s first reading'
export const FIRST_READING_BODY =
  'Figures appear here a minute or two after your inverter starts sending data to Volta.'

/** The live endpoint answers 404 `energy_not_found` until a home sends its first reading. */
export const isAwaitingFirstReading = (error: unknown) =>
  error instanceof ApiError && error.status === 404 && error.code === 'energy_not_found'

/** Fallback poll for the live snapshot while the socket is not delivering (connecting, reconnecting, offline). */
const LIVE_POLL_MS = 60_000

/** Today's summaries keep growing; past days only change if late readings arrive. */
const TODAY_REFRESH_MS = 5 * 60_000

/**
 * The live snapshot of the active home. The socket pushes each reading into this cache, so HTTP polling only runs
 * while the socket is not live. Pass `select` to subscribe to one slice: the component then re-renders only when that
 * slice changes, not on every reading.
 */
export function useLiveEnergy<T = LiveEnergy>(select?: (live: LiveEnergy) => T) {
  const householdId = useHousehold()
  const socket = useLiveSocketStatus()
  return useQuery({
    queryKey: qk.energy.live(householdId),
    queryFn: () => energyApi.live(householdId ?? undefined),
    select,
    staleTime: LIVE_POLL_MS,
    refetchInterval: socket.status === 'live' ? false : LIVE_POLL_MS,
  })
}

const selectTimeZone = (live: LiveEnergy) => live.location?.timezone ?? null

/** IANA zone of the active home's calendar day (from the live tick, else Asia/Kolkata). */
export function useHomeTimeZone() {
  const { data } = useLiveEnergy(selectTimeZone)
  return data || DEFAULT_HOME_TIMEZONE
}

/** Today's YYYY-MM-DD in the active home's zone. */
export function useHomeToday() {
  return isoDateInZone(new Date(), useHomeTimeZone())
}

/** The daily summary every "today" figure on Overview and Live Flow reads, so the two screens always agree. */
export function useDailySummary(date?: string) {
  const householdId = useHousehold()
  const today = useHomeToday()
  const day = date ?? today
  return useQuery({
    queryKey: qk.energy.daily(householdId, day),
    queryFn: () => energyApi.daily(day, householdId ?? undefined),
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
    // Same cadence as the daily summary, so the hourly curve and the day's totals never drift apart.
    refetchInterval: day === today ? TODAY_REFRESH_MS : false,
  })
}

export type DailyRangeResult = {
  /** Today's date in the home's zone (the last day of the range). */
  today: string
  /** One entry per day, oldest first; `summary` is null until loaded or when the request failed. */
  days: DayInput[]
  isPending: boolean
  isError: boolean
  /** False when the home has never sent a reading. */
  hasData: boolean
}

/** Map a range response onto the requested dates (a missing day stays null, never a fake zero). */
export function rangeDays(
  dates: readonly string[],
  summaries: readonly DailySummary[] | undefined,
  status: QueryStatus,
): DayInput[] {
  const byDate = new Map((summaries ?? []).map((summary) => [summary.date, summary]))
  return dates.map((date) => ({ date, summary: byDate.get(date) ?? null, status }))
}

/** One daily summary per local day for the last `days` days of the active home, oldest first, in ONE request. */
export function useDailyRange(days = 7): DailyRangeResult {
  const householdId = useHousehold()
  const timeZone = useHomeTimeZone()
  const dates = lastNDaysInZone(days, timeZone)
  const from = dates[0]!
  const today = dates.at(-1)!
  const query = useQuery({
    queryKey: qk.energy.dailyRange(householdId, from, today),
    queryFn: () => energyApi.dailyRange(from, today, householdId ?? undefined),
    staleTime: 60_000,
    refetchInterval: TODAY_REFRESH_MS,
  })
  return {
    today,
    days: rangeDays(dates, query.data?.days, query.status),
    isPending: query.isPending,
    isError: query.isError,
    hasData: query.data?.has_data ?? true,
  }
}

export function useEnergyProfile() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.profile(householdId),
    queryFn: () => energyApi.profile(householdId ?? undefined),
    staleTime: 10 * 60_000,
  })
}
