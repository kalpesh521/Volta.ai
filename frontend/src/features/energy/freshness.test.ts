import { describe, expect, it } from 'vitest'
import {
  CONNECTOR_FRESH_FALLBACK_MS,
  LIVE_MAX_AGE_MS,
  OFFLINE_AFTER_MS,
  ageInWords,
  freshForMs,
  freshness,
  readingTime,
} from './freshness'

const TZ = 'Asia/Kolkata'
// 2026-11-29 09:14:00 IST
const AT = Date.parse('2026-11-29T03:44:00Z')
const f = (ageMs: number, socketStatus: 'live' | 'offline' | 'reconnecting' = 'live') =>
  freshness({ lastDataAt: AT, now: AT + ageMs, socketStatus, timeZone: TZ })

describe('freshness', () => {
  it('says just "Live" while fresh, with the exact age only in the description', () => {
    const r = f(4_000)
    expect(r).toMatchObject({ state: 'live', label: 'Live', description: 'Live, updated 4 seconds ago' })
    expect(f(1_000).description).toBe('Live, updated 1 second ago')
    expect(f(LIVE_MAX_AGE_MS).state).toBe('live')
  })

  it('does not change its wording until the live window ends', () => {
    expect(f(4_000).nextChangeInMs).toBe(LIVE_MAX_AGE_MS - 4_000 + 1)
    expect(f(4_000).label).toBe(f(29_000).label)
  })

  it('treats small clock skew (reading slightly in the future) as fresh', () => {
    expect(f(-800)).toMatchObject({ state: 'live', description: 'Live, updated 0 seconds ago' })
  })

  it('goes amber with minutes once past the live window', () => {
    expect(f(LIVE_MAX_AGE_MS + 1)).toMatchObject({ state: 'stale', label: 'Data 1 min old' })
    expect(f(2 * 60_000 + 5_000)).toMatchObject({
      label: 'Data 2 min old',
      description: 'Data is 2 minutes old, last reading at 09:14',
      nextChangeInMs: 55_000,
    })
    expect(f(14 * 60_000 + 30_000).nextChangeInMs).toBe(30_000)
  })

  it('goes red with the last-data clock time beyond the offline threshold', () => {
    expect(f(OFFLINE_AFTER_MS)).toMatchObject({ state: 'stale' })
    const r = f(OFFLINE_AFTER_MS + 1)
    expect(r).toMatchObject({ state: 'offline', label: 'Offline · last data 09:14', nextChangeInMs: null })
    expect(r.description).toBe('Offline, showing the last data from 09:14 (15 minutes ago)')
  })

  it('names the day when the last data is not from today', () => {
    expect(f(26 * 3_600_000).label).toBe('Offline · last data 29 Nov, 09:14')
  })

  it('is offline at once when the socket is closed, even with recent data', () => {
    expect(f(5_000, 'offline')).toMatchObject({ state: 'offline', label: 'Offline · last data 09:14' })
    expect(f(5_000, 'reconnecting').state).toBe('live')
  })

  it('handles no data yet', () => {
    const base = { lastDataAt: null, now: AT, timeZone: TZ }
    expect(freshness({ ...base, socketStatus: 'connecting' })).toMatchObject({
      state: 'waiting',
      label: 'Connecting…',
    })
    expect(freshness({ ...base, socketStatus: 'offline' })).toMatchObject({
      state: 'offline',
      label: 'Offline',
    })
  })

  it('words ages', () => {
    expect(ageInWords(59_999)).toBe('59 seconds')
    expect(ageInWords(60_000)).toBe('1 minute')
    expect(ageInWords(3 * 3_600_000)).toBe('3 hours')
  })
})

describe('readingTime', () => {
  const received = Date.parse('2026-11-29T10:00:00Z')

  it('uses the reading timestamp, not when it arrived: a replayed 3 h old tick is 3 h old', () => {
    const at = readingTime('2026-11-29T07:00:00Z', received)
    expect(at).toBe(Date.parse('2026-11-29T07:00:00Z'))
    expect(freshness({ lastDataAt: at, now: received, socketStatus: 'live', timeZone: TZ }).state).toBe('offline')
  })

  it('caps a timestamp from the future at its receipt time, so it ages instead of staying live forever', () => {
    expect(readingTime('2026-11-29T18:00:00Z', received)).toBe(received)
    const later = received + 5 * 60_000
    expect(
      freshness({ lastDataAt: readingTime('2026-11-29T18:00:00Z', received), now: later, socketStatus: 'live', timeZone: TZ })
        .label,
    ).toBe('Data 5 min old')
  })

  it('is null without a usable timestamp and ignores an unknown receipt time', () => {
    expect(readingTime(undefined, received)).toBeNull()
    expect(readingTime('garbage', received)).toBeNull()
    expect(readingTime('2026-11-29T07:00:00Z', 0)).toBe(Date.parse('2026-11-29T07:00:00Z'))
  })
})

describe('freshForMs (source-aware staleness)', () => {
  it('keeps the short limit for demo data and gives a real inverter two poll intervals, never under an hour', () => {
    expect(freshForMs('simulator', 300)).toBe(LIVE_MAX_AGE_MS)
    expect(freshForMs(undefined, null)).toBe(LIVE_MAX_AGE_MS)
    expect(freshForMs('simulator', null, 5 * 60_000)).toBe(5 * 60_000)
    // Same floor as the backend (max(base, 2 x CONNECTOR_STALE_AFTER_SECONDS) = 1 h): the screen never calls stale
    // what alerts, rules and Suryaa still treat as current.
    expect(freshForMs('solaredge', 900)).toBe(60 * 60_000)
    expect(freshForMs('fronius', 300, 5 * 60_000)).toBe(60 * 60_000)
    expect(freshForMs('solaredge', 3600)).toBe(120 * 60_000)
  })

  it('falls back to an hour for a webhook or an unknown interval', () => {
    expect(freshForMs('webhook', null)).toBe(CONNECTOR_FRESH_FALLBACK_MS)
    expect(freshForMs('solaredge', undefined)).toBe(60 * 60_000)
    expect(freshForMs('solaredge', 0)).toBe(60 * 60_000)
  })
})

describe('freshness for a connected inverter', () => {
  const c = (ageMs: number, pollIntervalS: number | null = 900) =>
    freshness({
      lastDataAt: AT,
      now: AT + ageMs,
      socketStatus: 'live',
      timeZone: TZ,
      source: 'solaredge',
      pollIntervalS,
    })

  it('stays current and neutral within two poll intervals, saying the age plainly', () => {
    expect(c(20_000)).toMatchObject({ state: 'live', label: 'Updated just now' })
    expect(c(6 * 60_000 + 10_000)).toMatchObject({
      state: 'live',
      label: 'Updated 6 min ago',
      description: 'Updated 6 minutes ago, last reading at 09:14',
      nextChangeInMs: 50_000,
    })
    expect(c(30 * 60_000).state).toBe('live')
  })

  it('goes stale after the window and offline after twice that', () => {
    expect(c(60 * 60_000).state).toBe('live')
    expect(c(60 * 60_000 + 1).state).toBe('stale')
    expect(c(120 * 60_000).state).toBe('stale')
    expect(c(120 * 60_000 + 1).state).toBe('offline')
  })

  it('uses an hour for a webhook (no poll interval)', () => {
    expect(c(45 * 60_000, null)).toMatchObject({ state: 'live', label: 'Updated 45 min ago' })
    expect(c(61 * 60_000, null).state).toBe('stale')
  })

  it('still goes offline at once when the socket drops', () => {
    expect(
      freshness({
        lastDataAt: AT,
        now: AT + 60_000,
        socketStatus: 'offline',
        timeZone: TZ,
        source: 'webhook',
      }).state,
    ).toBe('offline')
  })
})
