import type { DailySummary } from '@/api/endpoints/energy'
import { calendarDayLabel, weekdayShort } from '@/lib/dates'
import { formatInr, formatNumber } from '@/lib/format'

/** Where a daily query is; mirrors TanStack Query's `status`. */
export type QueryStatus = 'pending' | 'error' | 'success'

export type DayInput = { date: string; summary: DailySummary | null; status: QueryStatus }

/**
 * - `data`: readings cover (almost) the whole elapsed day
 * - `partial`: readings for only part of the day (home created mid-day, ingest gap, or no coverage info)
 * - `nodata`: no stored readings (before the home existed, or never ingested) — never drawn as 0 kWh
 * - `loading` / `error`: the request has not answered
 */
export type DayState = 'data' | 'partial' | 'nodata' | 'loading' | 'error'

export type WeekBar = {
  date: string
  weekday: string
  isToday: boolean
  state: DayState
  /** kWh for `data`/`partial`, otherwise null. */
  kwh: number | null
  /** Full sentence for tooltips and screen readers. */
  description: string
}

export type WeekSeries = {
  bars: WeekBar[]
  /** Largest kWh among the visible days (0 when none has data). */
  maxKwh: number
  daysWithData: number
  hasPartial: boolean
  hasNoData: boolean
  /** Shown instead of an empty-looking chart while history is thin. */
  helper: string | null
}

export function dayState(summary: DailySummary | null, status: QueryStatus): DayState {
  if (status === 'pending' && !summary) return 'loading'
  if (status === 'error' && !summary) return 'error'
  if (!summary || summary.reading_count <= 0) return 'nodata'
  return summary.is_partial ? 'partial' : 'data'
}

/** "9 h 05 m" for a minute count. */
export function formatMinutes(minutes: number) {
  const total = Math.max(0, Math.round(minutes))
  const h = Math.floor(total / 60)
  const m = total % 60
  if (h === 0) return `${m} m`
  return `${h} h ${String(m).padStart(2, '0')} m`
}

/** "Data for 9 h 05 m of 24 h 00 m" when the API reports coverage, else null. */
export function coverageNote(summary: DailySummary | null | undefined): string | null {
  if (!summary || summary.reading_count <= 0) return null
  const covered = summary.covered_minutes
  const expected = summary.expected_minutes
  if (covered == null || expected == null || expected <= 0) return null
  return `Data for ${formatMinutes(Math.min(covered, expected))} of ${formatMinutes(expected)}`
}

export function historyHelper(daysWithData: number, total: number): string | null {
  if (daysWithData >= 2) return null
  const sofar = daysWithData === 0 ? 'no days yet' : '1 day so far'
  return `Your ${total}-day history fills in as Volta collects data — ${sofar}`
}

function describeDay(date: string, isToday: boolean, state: DayState, summary: DailySummary | null) {
  const day = `${calendarDayLabel(date)}${isToday ? ' (today)' : ''}`
  switch (state) {
    case 'loading':
      return `${day}: loading`
    case 'error':
      return `${day}: could not load`
    case 'nodata':
      return `${day}: No data`
    case 'partial': {
      const note = coverageNote(summary)
      return `${day}: ${formatNumber(summary!.solar_generation_kwh, 2)} kWh, partial day${note ? ` (${note.toLowerCase()})` : ''}`
    }
    case 'data':
      return `${day}: ${formatNumber(summary!.solar_generation_kwh, 2)} kWh${isToday ? ' so far' : ''}`
  }
}

export function buildWeekSeries(days: readonly DayInput[], today: string): WeekSeries {
  const bars = days.map<WeekBar>(({ date, summary, status }) => {
    const state = dayState(summary, status)
    const isToday = date === today
    return {
      date,
      weekday: weekdayShort(date),
      isToday,
      state,
      kwh: state === 'data' || state === 'partial' ? Math.max(0, summary!.solar_generation_kwh) : null,
      description: describeDay(date, isToday, state, summary),
    }
  })
  const withData = bars.filter((bar) => bar.kwh !== null)
  const settled = bars.every((bar) => bar.state !== 'loading')
  return {
    bars,
    maxKwh: Math.max(0, ...withData.map((bar) => bar.kwh ?? 0)),
    daysWithData: withData.length,
    hasPartial: bars.some((bar) => bar.state === 'partial'),
    hasNoData: bars.some((bar) => bar.state === 'nodata'),
    helper: settled ? historyHelper(withData.length, days.length) : null,
  }
}

export type TodayGeneration =
  | { kind: 'loading' }
  | { kind: 'error'; reason: string }
  | { kind: 'collecting'; reason: string }
  | { kind: 'value'; kwh: number; note: string | null }

export function todayGeneration(
  summary: DailySummary | null | undefined,
  status: QueryStatus,
  errorReason = 'Could not load today’s data',
): TodayGeneration {
  if (!summary) {
    if (status === 'pending') return { kind: 'loading' }
    if (status === 'error') return { kind: 'error', reason: errorReason }
    return { kind: 'collecting', reason: 'No readings stored yet today' }
  }
  if (summary.reading_count <= 0) return { kind: 'collecting', reason: 'No readings stored yet today' }
  return {
    kind: 'value',
    kwh: summary.solar_generation_kwh,
    note: summary.is_partial ? (coverageNote(summary) ?? 'Partial day') : null,
  }
}

export type SavingsState =
  | { kind: 'loading' }
  | { kind: 'value'; inr: number; text: string }
  | { kind: 'unavailable'; text: string; detail: string; action?: 'tariff' }

/** Never "loading" once the query has settled — errors and missing tariffs become explicit states. */
export function savingsState(summary: DailySummary | null | undefined, status: QueryStatus): SavingsState {
  if (!summary) {
    if (status === 'pending') return { kind: 'loading' }
    if (status === 'error') return { kind: 'unavailable', text: '—', detail: 'Couldn’t load today’s data' }
    return { kind: 'unavailable', text: '—', detail: 'Not enough data yet' }
  }
  if (summary.estimated_savings != null && summary.reading_count > 0) {
    return { kind: 'value', inr: summary.estimated_savings, text: formatInr(summary.estimated_savings) }
  }
  const reason =
    summary.savings_unavailable_reason ??
    (summary.reading_count <= 0 ? 'no_data' : summary.tariff_rate == null ? 'no_tariff' : 'no_data')
  switch (reason) {
    case 'off_grid':
      return { kind: 'unavailable', text: 'N/A', detail: 'Off-grid · no grid tariff to compare' }
    case 'no_tariff':
      return { kind: 'unavailable', text: '—', detail: 'Set your tariff to see savings', action: 'tariff' }
    default:
      return { kind: 'unavailable', text: '—', detail: 'Not enough data yet' }
  }
}
