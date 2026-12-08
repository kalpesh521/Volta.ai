import { describe, expect, it } from 'vitest'
import type { DailySummary } from '@/api/endpoints/energy'
import { ApiError } from '@/api/errors'
import { isAwaitingFirstReading, rangeDays } from './queries'

const day = (date: string) => ({ date, reading_count: 10 }) as DailySummary

describe('rangeDays', () => {
  it('maps the range response onto the requested dates, oldest first, leaving gaps empty', () => {
    const out = rangeDays(['2026-11-27', '2026-11-28', '2026-11-29'], [day('2026-11-29'), day('2026-11-27')], 'success')
    expect(out.map((d) => [d.date, d.summary?.date ?? null, d.status])).toEqual([
      ['2026-11-27', '2026-11-27', 'success'],
      ['2026-11-28', null, 'success'],
      ['2026-11-29', '2026-11-29', 'success'],
    ])
  })

  it('carries a pending or failed request to every day', () => {
    expect(rangeDays(['2026-11-29'], undefined, 'pending')).toEqual([
      { date: '2026-11-29', summary: null, status: 'pending' },
    ])
    expect(rangeDays(['2026-11-29'], undefined, 'error')[0]!.status).toBe('error')
  })
})

describe('isAwaitingFirstReading', () => {
  it('is true only for the "no telemetry yet" 404', () => {
    expect(isAwaitingFirstReading(new ApiError(404, 'energy_not_found', 'No telemetry'))).toBe(true)
    expect(isAwaitingFirstReading(new ApiError(404, 'not_found', 'x'))).toBe(false)
    expect(isAwaitingFirstReading(new ApiError(500, 'energy_not_found', 'x'))).toBe(false)
    expect(isAwaitingFirstReading(new Error('x'))).toBe(false)
  })
})
