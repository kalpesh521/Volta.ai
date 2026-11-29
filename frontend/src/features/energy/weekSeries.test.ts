import { describe, expect, it } from 'vitest'
import type { DailySummary } from '@/api/endpoints/energy'
import {
  buildWeekSeries,
  coverageNote,
  dayState,
  formatMinutes,
  historyHelper,
  savingsState,
  todayGeneration,
  type DayInput,
} from './weekSeries'

const summary = (over: Partial<DailySummary> = {}): DailySummary => ({
  household_id: 'home_1',
  date: '2026-11-29',
  timezone: 'Asia/Kolkata',
  reading_count: 1440,
  peak_load_kw: 2,
  estimated_savings: null,
  tariff_rate: null,
  solar_generation_kwh: 5,
  home_consumption_kwh: 3,
  grid_import_kwh: 0,
  grid_export_kwh: 0,
  battery_charge_kwh: 1,
  battery_discharge_kwh: 1,
  covered_minutes: 1440,
  expected_minutes: 1440,
  coverage_ratio: 1,
  is_partial: false,
  ...over,
})

const empty = (date: string) =>
  summary({ date, reading_count: 0, solar_generation_kwh: 0, covered_minutes: 0 })

// Home created on Sat 28 Nov at 11:35 IST; today is Sun 29 Nov (partial, after an ingest gap).
const week: DayInput[] = [
  { date: '2026-11-23', summary: empty('2026-11-23'), status: 'success' },
  { date: '2026-11-24', summary: empty('2026-11-24'), status: 'success' },
  { date: '2026-11-25', summary: empty('2026-11-25'), status: 'success' },
  { date: '2026-11-26', summary: empty('2026-11-26'), status: 'success' },
  { date: '2026-11-27', summary: empty('2026-11-27'), status: 'success' },
  {
    date: '2026-11-28',
    summary: summary({
      date: '2026-11-28',
      solar_generation_kwh: 4.745,
      covered_minutes: 539,
      is_partial: true,
    }),
    status: 'success',
  },
  {
    date: '2026-11-29',
    summary: summary({
      solar_generation_kwh: 5.24,
      covered_minutes: 536,
      expected_minutes: 1167,
      is_partial: true,
    }),
    status: 'success',
  },
]

describe('buildWeekSeries', () => {
  it('labels the real weekdays ending today and marks today', () => {
    const series = buildWeekSeries(week, '2026-11-29')
    expect(series.bars.map((bar) => bar.weekday)).toEqual(['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])
    expect(series.bars.map((bar) => bar.isToday)).toEqual([false, false, false, false, false, false, true])
  })

  it('never turns a day without readings into a 0 kWh bar', () => {
    const series = buildWeekSeries(week, '2026-11-29')
    expect(series.bars.slice(0, 5).every((bar) => bar.state === 'nodata' && bar.kwh === null)).toBe(true)
    expect(series.bars[0]!.description).toBe('Mon, 23 Nov: No data')
    expect(series.hasNoData).toBe(true)
  })

  it('marks partial days, keeps their kWh and scales to the visible max', () => {
    const series = buildWeekSeries(week, '2026-11-29')
    expect(series.bars[5]).toMatchObject({ state: 'partial', kwh: 4.745 })
    expect(series.bars[6]).toMatchObject({ state: 'partial', kwh: 5.24 })
    expect(series.maxKwh).toBe(5.24)
    expect(series.daysWithData).toBe(2)
    expect(series.hasPartial).toBe(true)
    expect(series.helper).toBeNull()
    expect(series.bars[6]!.description).toBe(
      'Sun, 29 Nov (today): 5.24 kWh, partial day (data for 8 h 56 m of 19 h 27 m)',
    )
  })

  it('shows the fill-in helper while fewer than two days have data', () => {
    const oneDay = week.map((day) => (day.date === '2026-11-28' ? { ...day, summary: empty(day.date) } : day))
    const series = buildWeekSeries(oneDay, '2026-11-29')
    expect(series.daysWithData).toBe(1)
    expect(series.helper).toBe('Your 7-day history fills in as Volta collects data — 1 day so far')
  })

  it('keeps loading and failed days distinct from no-data days', () => {
    const days: DayInput[] = [
      { date: '2026-11-28', summary: null, status: 'pending' },
      { date: '2026-11-29', summary: null, status: 'error' },
    ]
    const series = buildWeekSeries(days, '2026-11-29')
    expect(series.bars.map((bar) => bar.state)).toEqual(['loading', 'error'])
    expect(series.helper).toBeNull() // not settled yet
    expect(series.maxKwh).toBe(0)
  })

  it('treats a complete day as data', () => {
    expect(dayState(summary(), 'success')).toBe('data')
    expect(dayState(summary({ is_partial: undefined }), 'success')).toBe('data')
    // A cached summary stays visible during a background refetch error.
    expect(dayState(summary(), 'error')).toBe('data')
  })
})

describe('helpers', () => {
  it('formats coverage', () => {
    expect(formatMinutes(539)).toBe('8 h 59 m')
    expect(formatMinutes(45)).toBe('45 m')
    expect(coverageNote(summary({ covered_minutes: 539, expected_minutes: 1440 }))).toBe(
      'Data for 8 h 59 m of 24 h 00 m',
    )
    expect(coverageNote(summary({ covered_minutes: undefined }))).toBeNull()
    expect(coverageNote(empty('2026-11-27'))).toBeNull()
    expect(historyHelper(0, 7)).toBe('Your 7-day history fills in as Volta collects data — no days yet')
    expect(historyHelper(3, 7)).toBeNull()
  })

  it('describes today honestly', () => {
    expect(todayGeneration(undefined, 'pending')).toEqual({ kind: 'loading' })
    expect(todayGeneration(undefined, 'error', 'boom')).toEqual({ kind: 'error', reason: 'boom' })
    expect(todayGeneration(empty('2026-11-29'), 'success')).toEqual({
      kind: 'collecting',
      reason: 'No readings stored yet today',
    })
    expect(
      todayGeneration(summary({ is_partial: true, covered_minutes: 60, expected_minutes: 120 }), 'success'),
    ).toEqual({ kind: 'value', kwh: 5, note: 'Data for 1 h 00 m of 2 h 00 m' })
    expect(todayGeneration(summary(), 'success')).toEqual({ kind: 'value', kwh: 5, note: null })
  })

  it('resolves savings to a value or an explicit reason, never endless loading', () => {
    expect(savingsState(undefined, 'pending')).toEqual({ kind: 'loading' })
    expect(savingsState(undefined, 'error')).toMatchObject({
      kind: 'unavailable',
      detail: 'Couldn’t load today’s data',
    })
    expect(savingsState(summary({ estimated_savings: 42.4 }), 'success')).toMatchObject({
      kind: 'value',
      inr: 42.4,
    })
    expect(savingsState(summary({ savings_unavailable_reason: 'off_grid' }), 'success')).toMatchObject({
      text: 'N/A',
      detail: 'Off-grid · no grid tariff to compare',
    })
    expect(savingsState(summary({ savings_unavailable_reason: 'no_tariff' }), 'success')).toMatchObject({
      action: 'tariff',
    })
    expect(savingsState(empty('2026-11-29'), 'success')).toMatchObject({ detail: 'Not enough data yet' })
    // Older API without the reason field: infer from tariff_rate.
    expect(savingsState(summary({ savings_unavailable_reason: undefined }), 'success')).toMatchObject({
      action: 'tariff',
    })
  })
})
