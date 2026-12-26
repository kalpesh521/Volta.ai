import { describe, expect, it } from 'vitest'
import type { EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { isGridDown } from './grid'
import { dataSources, onlineCount } from './health'
import { clampPercent, formatBackup, outagePlan, projection } from './outage'

type Profile = Parameters<typeof outagePlan>[1] & object

const device = (name: string, kw: number, critical: boolean) => ({
  device_id: name,
  device_name: name,
  device_type: name,
  rated_power_kw: kw,
  critical,
  controllable: !critical,
})

const profile = (over: Partial<EnergyProfile> = {}): Profile => ({
  battery_present: true,
  battery_capacity_kwh: 10,
  battery_minimum_soc_percent: 20,
  inverter_capacity_kw: 5,
  grid_available: true,
  solar_capacity_kwp: 4,
  devices: [device('Fridge', 0.15, true), device('Fan', 0.1, true), device('AC', 1.5, false)],
  ...over,
})

const live = (soc: number, loadKw = 1.2) =>
  ({ battery: { soc_percent: soc } as LiveEnergy['battery'], load: { power_kw: loadKw } as LiveEnergy['load'] }) as Pick<
    LiveEnergy,
    'battery' | 'load'
  >

describe('outagePlan', () => {
  it('is an honest no-backup state for an on-grid home', () => {
    expect(outagePlan(live(0), profile({ battery_present: false, battery_capacity_kwh: 0 }))).toEqual({ kind: 'no_battery' })
    expect(outagePlan(undefined, profile({ battery_present: false }))).toEqual({ kind: 'no_battery' })
  })

  it('waits for both the profile and the live reading', () => {
    expect(outagePlan(live(50), undefined)).toBeNull()
    expect(outagePlan(undefined, profile())).toBeNull()
  })

  it('uses usable energy above the reserve × 0.9 over critical load + 0.05 kW idle', () => {
    const plan = outagePlan(live(60), profile())
    if (plan?.kind !== 'battery') throw new Error('expected a battery plan')
    // 10 kWh × (60 − 20)% = 4 kWh; 4 × 0.9 / (0.25 + 0.05) = 12 h
    expect(plan.usableKwh).toBeCloseTo(4)
    expect(plan.loadKw).toBeCloseTo(0.25)
    expect(plan.loadSource).toBe('critical_devices')
    expect(plan.hours).toBeCloseTo(12)
    expect(plan.essentials.map((d) => d.device_name)).toEqual(['Fridge', 'Fan'])
    expect(plan.others.map((d) => d.device_name)).toEqual(['AC'])
    expect(plan.daytimePv).toBe(true)
  })

  it('falls back to the measured load when nothing is marked essential', () => {
    const plan = outagePlan(live(60, 0.85), profile({ devices: [device('AC', 1.5, false)] }))
    if (plan?.kind !== 'battery') throw new Error('expected a battery plan')
    expect(plan.loadSource).toBe('measured')
    expect(plan.hours).toBeCloseTo((4 * 0.9) / 0.9)
  })

  it('gives zero hours at or below the reserve and clamps a bad SoC', () => {
    const at = outagePlan(live(20), profile())
    const below = outagePlan(live(-5), profile())
    expect(at?.kind === 'battery' && at.hours).toBe(0)
    expect(below?.kind === 'battery' && below.socPercent).toBe(0)
  })

  it('warns when essentials exceed the inverter backup rating', () => {
    const plan = outagePlan(live(80), profile({ devices: [device('Pump', 3, true), device('AC', 2.5, true)] }))
    expect(plan?.kind === 'battery' && plan.overRating).toBe(true)
    const fine = outagePlan(live(80), profile())
    expect(fine?.kind === 'battery' && fine.overRating).toBe(false)
  })

  it('has no daytime-solar note for an off-grid home (no power cuts there)', () => {
    const plan = outagePlan(live(80), profile({ grid_available: false }))
    expect(plan?.kind === 'battery' && plan.daytimePv).toBe(false)
  })
})

describe('formatBackup and projection', () => {
  it('caps the display at 24 h+', () => {
    expect(formatBackup(23.5)).toBe('23 h 30 m')
    expect(formatBackup(24)).toBe('24 h+')
    expect(formatBackup(400)).toBe('24 h+')
    expect(formatBackup(null)).toBe('—')
  })

  it('projects from the SoC to the reserve with clock labels, capped at a day', () => {
    const plan = outagePlan(live(60), profile())
    if (plan?.kind !== 'battery') throw new Error('expected a battery plan')
    const now = new Date('2026-12-04T14:30:00Z') // 20:00 IST
    const { points, labels } = projection(plan, now, 'Asia/Kolkata')
    expect(points[0]!.y).toBe(60)
    expect(points.at(-1)!.y).toBeCloseTo(20)
    expect(labels).toEqual(['20:00', '23:00', '02:00', '05:00', '08:00'])
    const long = { ...plan, hours: 48 }
    expect(projection(long, now, 'Asia/Kolkata').points.at(-1)!.y).toBeCloseTo(40) // half the drop in 24 of 48 h
  })

  it('clamps percentages', () => {
    expect([clampPercent(-3), clampPercent(140), clampPercent(Number.NaN), clampPercent(42)]).toEqual([0, 100, 0, 42])
  })
})

describe('isGridDown', () => {
  const grid = (status: string, available?: boolean) => ({ grid: { status, available } as LiveEnergy['grid'] })

  it('prefers the live grid.available flag', () => {
    expect(isGridDown(grid('weird', false))).toBe(true)
    expect(isGridDown(grid('outage', true))).toBe(false)
  })

  it('falls back to the backend outage statuses', () => {
    for (const status of ['outage', 'OFF', 'disconnected', 'islanded', 'down', 'offline', 'unavailable']) {
      expect(isGridDown(grid(status))).toBe(true)
    }
    expect(isGridDown(grid('available'))).toBe(false)
  })

  it('never calls an off-grid home "down"', () => {
    expect(isGridDown(grid('off_grid', false))).toBe(false)
    expect(isGridDown(undefined)).toBe(false)
  })
})

describe('dataSources', () => {
  const now = new Date('2026-12-04T06:30:00Z')
  const reading = (over: Partial<LiveEnergy> = {}) =>
    ({
      timestamp: '2026-12-04T06:29:00Z',
      data_quality: 'good',
      battery: { status: 'charging', fault_code: null },
      grid: { status: 'outage' },
      weather: { timestamp: '2026-12-04T06:00:00Z' },
      devices: [],
      ...over,
    }) as unknown as LiveEnergy

  const state = (sources: ReturnType<typeof dataSources>, name: string) => sources.find((s) => s.name === name)?.state

  it('judges the grid meter by fresh data, not by a power cut', () => {
    const sources = dataSources(reading(), { batteryPresent: true, gridConnected: true, now })
    expect(state(sources, 'Grid meter')).toBe('ok')
    const old = dataSources(reading({ timestamp: '2026-12-04T06:00:00Z' }), { batteryPresent: true, gridConnected: true, now })
    expect(state(old, 'Grid meter')).toBe('stale')
  })

  it('gives a real inverter two poll intervals, never under an hour, before calling it stale', () => {
    const halfHour = { timestamp: '2026-12-04T06:00:00Z', data_source: 'solaredge' }
    const ninetyMin = { timestamp: '2026-12-04T05:00:00Z', data_source: 'solaredge' }
    const opts = { batteryPresent: true, gridConnected: true, now }
    expect(state(dataSources(reading(halfHour), { ...opts, pollIntervalS: 600 }), 'Inverter')).toBe('ok')
    expect(state(dataSources(reading(ninetyMin), { ...opts, pollIntervalS: 900 }), 'Inverter')).toBe('stale')
    expect(state(dataSources(reading(ninetyMin), { ...opts, pollIntervalS: 3600 }), 'Inverter')).toBe('ok')
    expect(state(dataSources(reading({ ...halfHour, data_source: 'webhook' }), opts), 'Inverter')).toBe('ok')
    expect(state(dataSources(reading({ ...ninetyMin, data_source: 'webhook' }), opts), 'Inverter')).toBe('stale')
    expect(state(dataSources(reading({ ...halfHour, data_source: 'simulator' }), opts), 'Inverter')).toBe('stale')
  })

  it('treats degraded or disconnected data as an inverter fault, and a fault code as a battery fault', () => {
    const sources = dataSources(reading({ data_quality: 'degraded', battery: { status: 'idle', fault_code: 'E12' } as LiveEnergy['battery'] }), {
      batteryPresent: true,
      gridConnected: true,
      now,
    })
    expect(state(sources, 'Inverter')).toBe('fault')
    expect(state(sources, 'Battery')).toBe('fault')
  })

  it('shows "not installed" for a missing battery and does not count it', () => {
    const sources = dataSources(reading(), { batteryPresent: false, gridConnected: true, now })
    expect(state(sources, 'Battery')).toBe('absent')
    expect(onlineCount(sources)).toEqual({ online: 3, total: 3 })
  })

  it('labels the weather feed as a service, stale after two hours', () => {
    const sources = dataSources(reading({ weather: { timestamp: '2026-12-04T03:00:00Z' } as LiveEnergy['weather'] }), {
      batteryPresent: true,
      gridConnected: true,
      now,
    })
    expect(state(sources, 'Weather service')).toBe('stale')
  })
})

describe('battery level not reported by the inverter (null)', () => {
  const unreported = { battery: { soc_percent: null } as LiveEnergy['battery'], load: { power_kw: 1 } as LiveEnergy['load'] }

  it('gives no backup estimate rather than an empty battery', () => {
    expect(outagePlan(unreported, profile())).toEqual({ kind: 'level_unknown', reservePercent: 20 })
  })

  it('a home without a battery is still "no battery", whatever the level says', () => {
    expect(outagePlan(unreported, profile({ battery_present: false }))).toEqual({ kind: 'no_battery' })
  })

  it('never marks the battery as faulty or low because the level is missing', () => {
    const now = new Date('2026-12-04T06:30:00Z')
    const reading = {
      timestamp: '2026-12-04T06:29:00Z',
      data_quality: 'partial',
      battery: { status: 'charging', fault_code: null, soc_percent: null },
      grid: { status: 'available' },
      weather: null,
      devices: [],
    } as unknown as LiveEnergy
    const sources = dataSources(reading, { batteryPresent: true, gridConnected: true, now })
    expect(sources.find((s) => s.name === 'Battery')).toEqual({ name: 'Battery', state: 'ok', detail: 'Level not reported' })
    // "partial" data from a real inverter is healthy, not an inverter fault.
    expect(sources.find((s) => s.name === 'Inverter')?.state).toBe('ok')
  })
})
