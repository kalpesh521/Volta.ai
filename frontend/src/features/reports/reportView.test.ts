import { describe, expect, it } from 'vitest'
import { billLabel, reportStatus, trendLabel, trendSeries } from './reportView'

type R = { kind: 'weekly' | 'monthly'; period_start: string; id: string }

describe('trendLabel', () => {
  it('names a month and a week by their start, never by a key fragment like "-10"', () => {
    expect(trendLabel({ kind: 'monthly', period_start: '2026-10-01' })).toBe('Oct')
    expect(trendLabel({ kind: 'weekly', period_start: '2026-11-09' })).toBe('9 Nov')
  })
})

describe('trendSeries', () => {
  const newestFirst: R[] = [
    { kind: 'weekly', period_start: '2026-11-09', id: 'w46' },
    { kind: 'monthly', period_start: '2026-10-01', id: 'm10' },
    { kind: 'weekly', period_start: '2026-11-02', id: 'w45' },
    { kind: 'weekly', period_start: '2026-10-26', id: 'w44' },
  ]

  it('keeps one kind (the newest report’s) and puts the oldest first', () => {
    expect(trendSeries(newestFirst).map((r) => r.id)).toEqual(['w44', 'w45', 'w46'])
    expect(trendSeries(newestFirst.slice(1)).map((r) => r.id)).toEqual(['m10'])
  })

  it('keeps the newest `max` periods', () => {
    expect(trendSeries(newestFirst, 2).map((r) => r.id)).toEqual(['w45', 'w46'])
    expect(trendSeries([])).toEqual([])
  })
})

describe('reportStatus', () => {
  it('is complete only when every day had readings', () => {
    expect(reportStatus({ days_with_data: 7, days_expected: 7 })).toEqual({ label: 'Complete', tone: 'green' })
    expect(reportStatus({ days_with_data: 5, days_expected: 7 })).toEqual({ label: 'Partial · 5/7 days', tone: 'yellow' })
  })
})

describe('billLabel', () => {
  it('calls a week’s figure a grid cost and a month’s a bill', () => {
    expect(billLabel('weekly')).toBe('Grid cost this week (est.)')
    expect(billLabel('monthly')).toBe('Electricity bill (est.)')
  })
})
