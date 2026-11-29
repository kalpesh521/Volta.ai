import { describe, expect, it } from 'vitest'
import {
  addDays,
  calendarDayLabel,
  formatDay,
  formatTime,
  greeting,
  isoDate,
  isoDateInZone,
  lastNDays,
  lastNDaysInZone,
  relativeAge,
  weekdayInitial,
  weekdayShort,
} from './dates'

describe('dates', () => {
  it('formats local ISO dates and windows', () => {
    expect(isoDate(new Date(2026, 0, 5))).toBe('2026-01-05')
    expect(lastNDays(3, new Date(2026, 2, 1))).toEqual(['2026-02-27', '2026-02-28', '2026-03-01'])
  })

  it('builds calendar days in the home zone, not the browser zone', () => {
    // 20:00 UTC on the 28th is already 01:30 on the 29th in India.
    const late = new Date('2026-11-28T20:00:00Z')
    expect(isoDateInZone(late, 'Asia/Kolkata')).toBe('2026-11-29')
    expect(isoDateInZone(late, 'UTC')).toBe('2026-11-28')
    expect(isoDateInZone(late, 'Not/AZone')).toBe(isoDate(late))
    expect(lastNDaysInZone(7, 'Asia/Kolkata', late)).toEqual([
      '2026-11-23',
      '2026-11-24',
      '2026-11-25',
      '2026-11-26',
      '2026-11-27',
      '2026-11-28',
      '2026-11-29',
    ])
    expect(addDays('2026-03-01', -1)).toBe('2026-02-28')
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(weekdayShort('2026-11-29')).toBe('Sun')
    expect(calendarDayLabel('2026-11-23')).toBe('Mon, 23 Nov')
  })

  it('describes data age for freshness badges', () => {
    expect(relativeAge(0, 4_000)).toBe('4 s ago')
    expect(relativeAge(0, 12 * 60_000)).toBe('12 min ago')
  })

  it('greets by time of day', () => {
    expect(greeting(new Date(2026, 0, 1, 9))).toBe('Good morning')
    expect(greeting(new Date(2026, 0, 1, 14))).toBe('Good afternoon')
    expect(greeting(new Date(2026, 0, 1, 20))).toBe('Good evening')
  })

  it('never throws on bad timestamps from the API or the model', () => {
    expect(formatTime('2026-11-28T12:49:38.001852+05:30')).toMatch(/^\d{2}:\d{2}$/)
    expect(() => formatTime('not a date')).not.toThrow()
    expect(formatTime('live data')).toBe('live data')
    expect(formatTime(null)).toBe('—')
    expect(formatTime('')).toBe('—')
    expect(formatDay(undefined, 'n/a')).toBe('n/a')
    expect(weekdayInitial('2026-11-23')).toBe('M')
    expect(weekdayInitial('bogus')).toBe('B')
  })
})
