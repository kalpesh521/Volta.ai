import { describe, expect, it } from 'vitest'
import type { DailySummary, HourlyBucket, HourlySummary, LiveEnergy } from '@/api/endpoints/energy'
import type { Notification } from '@/api/endpoints/notifications'
import {
  batteryOutlook,
  batteryOutlookText,
  batteryToday,
  buildWeekEnergy,
  clockInZone,
  gridNetText,
  gridToday,
  homeGreeting,
  kwhNumber,
  systemHealth,
  todayTimeline,
} from './overviewView'

const TZ = 'Asia/Kolkata'

const daily = (over: Partial<DailySummary> = {}): DailySummary => ({
  household_id: 'h',
  date: '2026-11-29',
  timezone: TZ,
  reading_count: 100,
  peak_load_kw: 2,
  estimated_savings: null,
  tariff_rate: null,
  solar_generation_kwh: 12,
  home_consumption_kwh: 10,
  grid_import_kwh: 2,
  grid_export_kwh: 4,
  battery_charge_kwh: 5,
  battery_discharge_kwh: 3,
  ...over,
})

const live = (over: {
  load?: number
  charge?: number
  discharge?: number
  stored?: number
  grid?: string
}): LiveEnergy =>
  ({
    solar: { power_kw: 0 },
    load: { power_kw: over.load ?? 1 },
    battery: {
      charge_power_kw: over.charge ?? 0,
      discharge_power_kw: over.discharge ?? 0,
      energy_available_kwh: over.stored ?? 0,
    },
    grid: { status: over.grid ?? 'available', import_power_kw: 0, export_power_kw: 0 },
  }) as unknown as LiveEnergy

const battery = { battery_present: true, battery_capacity_kwh: 10, battery_minimum_soc_percent: 20 }
// 20:00 IST
const NOW = new Date('2026-11-29T14:30:00Z')

describe('kwhNumber', () => {
  it('matches formatKwh rounding', () => {
    expect(kwhNumber(3.456)).toBe('3.46')
    expect(kwhNumber(12.34)).toBe('12.3')
  })
})

describe('gridToday', () => {
  it('returns null without readings', () => {
    expect(gridToday(daily({ reading_count: 0 }))).toBeNull()
    expect(gridToday(undefined)).toBeNull()
  })
  it('computes net direction and carries no rupee figure (savings has its own tile)', () => {
    const g = gridToday(daily())!
    expect(g).toEqual({ importKwh: 2, exportKwh: 4, netKwh: 2, netDirection: 'export' })
    expect(gridNetText(g)).toBe('Net export 2.00 kWh')
  })
  it('calls tiny nets balanced', () => {
    expect(gridToday(daily({ grid_import_kwh: 1, grid_export_kwh: 1.01 }))!.netDirection).toBe('balanced')
    expect(gridNetText(gridToday(daily({ grid_export_kwh: 0 }))!)).toBe('Net import 2.00 kWh')
  })
})

describe('batteryToday', () => {
  it('reads charge and discharge energy', () => {
    expect(batteryToday(daily())).toEqual({ chargedKwh: 5, dischargedKwh: 3 })
    expect(batteryToday(daily({ reading_count: 0 }))).toBeNull()
  })
})

describe('batteryOutlook', () => {
  it('subtracts the reserve and gives a clock time in the home zone', () => {
    // 6 kWh stored, 2 kWh reserve → 4 kWh at 1 kW = 4 h → 00:00 IST
    const o = batteryOutlook(live({ discharge: 1, stored: 6 }), battery, NOW, TZ)
    expect(o).toMatchObject({ kind: 'lasts', hours: 4, reservePct: 20 })
    expect(batteryOutlookText(o)).toMatch(/^Lasts until ~(00|24):00 at current use$/)
  })
  it('reports the reserve when nothing usable is left', () => {
    const o = batteryOutlook(live({ discharge: 1, stored: 2 }), battery, NOW, TZ)
    expect(batteryOutlookText(o)).toBe('At the 20% reserve')
  })
  it('drops the clock time beyond a day', () => {
    const o = batteryOutlook(live({ load: 0.1, discharge: 0.1, stored: 10 }), battery, NOW, TZ)
    expect(o).toMatchObject({ kind: 'lasts', until: null })
    expect(batteryOutlookText(o)).toBe('Over 24 h above reserve at current use')
  })
  it('says when the battery will be full while charging', () => {
    const o = batteryOutlook(live({ charge: 2, stored: 6 }), battery, NOW, TZ)
    expect(o).toMatchObject({ kind: 'charging', hours: 2 })
    expect(batteryOutlookText(o)).toBe('Full by ~22:00 at this rate')
    expect(batteryOutlook(live({ charge: 2, stored: 10 }), battery, NOW, TZ)).toEqual({ kind: 'full' })
  })
  it('only forecasts "lasts until" while discharging or in an outage; otherwise says what it holds', () => {
    const idle = batteryOutlook(live({ load: 1, stored: 6 }), battery, NOW, TZ)
    expect(idle).toEqual({ kind: 'holding', aboveReserveKwh: 4, reservePct: 20 })
    expect(batteryOutlookText(idle)).toBe('Holding 4.00 kWh above the 20% reserve')
    const outage = batteryOutlook(live({ load: 1, stored: 6, grid: 'outage' }), battery, NOW, TZ)
    expect(outage).toMatchObject({ kind: 'lasts', hours: 4 })
  })
  it('is unknown without a battery or live data', () => {
    expect(batteryOutlook(undefined, battery, NOW, TZ)).toEqual({ kind: 'unknown' })
    expect(batteryOutlook(live({}), { ...battery, battery_present: false }, NOW, TZ)).toEqual({
      kind: 'unknown',
    })
    expect(batteryOutlookText({ kind: 'unknown' })).toBeNull()
  })
})

describe('buildWeekEnergy', () => {
  it('pairs solar and home, keeps no-data days null, scales to the larger series', () => {
    const w = buildWeekEnergy(
      [
        { date: '2026-11-27', summary: null, status: 'success' },
        { date: '2026-11-28', summary: daily({ home_consumption_kwh: 15 }), status: 'success' },
        { date: '2026-11-29', summary: daily({ is_partial: true }), status: 'success' },
      ],
      '2026-11-29',
    )
    expect(w.days.map((d) => d.homeKwh)).toEqual([null, 15, 10])
    expect(w.days.map((d) => d.kwh)).toEqual([null, 12, 12])
    expect(w.maxEnergyKwh).toBe(15)
    expect(w.maxGridKwh).toBe(4)
    expect(w.hasNoData).toBe(true)
    expect(w.hasPartial).toBe(true)
    expect(w.days[0]!.energyDescription).toMatch(/No data/)
    expect(w.days[1]!.energyDescription).toBe('Sat, 28 Nov: solar 12.0 kWh, home used 15.0 kWh')
    expect(w.days[2]!.gridDescription).toBe(
      'Sun, 29 Nov (today so far): imported 2.00 kWh, exported 4.00 kWh, partial day',
    )
  })
})

// ---------------------------------------------------------------------------------------------------------------

const ist = (hour: number) => new Date(Date.UTC(2026, 10, 28, 18, 30) + hour * 3_600_000).toISOString()

const bucket = (hour: number, over: Partial<HourlyBucket> = {}): HourlyBucket => ({
  hour_start: ist(hour),
  reading_count: 60,
  solar_generation_kwh: 0,
  home_consumption_kwh: 0.4,
  grid_import_kwh: 0,
  grid_export_kwh: 0,
  battery_charge_kwh: 0,
  battery_discharge_kwh: 0.4,
  ...over,
})

const hourly = (buckets: HourlyBucket[]): HourlySummary => ({
  household_id: 'h',
  date: '2026-11-29',
  timezone: TZ,
  buckets,
})

const fullDay = () =>
  Array.from({ length: 20 }, (_, h) => {
    if (h < 6 || h > 17) return bucket(h)
    const solar = [0.1, 0.8, 1.5, 2.2, 2.6, 2.9, 2.7, 2.1, 1.4, 0.7, 0.2, 0.06][h - 6]!
    return bucket(h, {
      solar_generation_kwh: solar,
      battery_charge_kwh: h >= 7 && h <= 13 ? 0.8 : 0,
      battery_discharge_kwh: h >= 16 ? 0.3 : 0,
      grid_export_kwh: h >= 10 && h <= 13 ? 0.5 : 0,
      home_consumption_kwh: h === 13 ? 1.9 : 0.5,
    })
  })

describe('clockInZone', () => {
  it('formats on the home clock', () => {
    expect(clockInZone(new Date(ist(6)).getTime(), TZ)).toBe('06:00')
    expect(clockInZone(new Date(ist(0)).getTime(), TZ)).toBe('00:00')
  })
})

describe('todayTimeline', () => {
  it('derives starts, peaks and evening takeover for a hybrid home', () => {
    const events = todayTimeline({ hourly: hourly(fullDay()), kind: 'hybrid', now: NOW })
    const titles = events.map((e) => `${e.time} ${e.title}`)
    expect(titles).toEqual([
      '06:00 Solar started generating',
      '07:00 Battery started charging',
      '10:00 Started exporting to the grid',
      '11:00 Best solar hour so far',
      '13:00 Highest home use so far',
      '16:00 Battery began powering the home',
    ])
    expect(events.find((e) => e.title === 'Best solar hour so far')!.detail).toBe(
      '2.90 kWh between 11:00 and 12:00',
    )
  })

  it('does not call out a home-use peak when use is flat', () => {
    const flat = fullDay().map((b) => ({ ...b, home_consumption_kwh: 0.5 }))
    const titles = todayTimeline({ hourly: hourly(flat), kind: 'hybrid', now: NOW }).map((e) => e.title)
    expect(titles).not.toContain('Highest home use so far')
  })

  it('omits grid events for off-grid homes and battery events for on-grid homes', () => {
    const off = todayTimeline({ hourly: hourly(fullDay()), kind: 'off_grid', now: NOW }).map((e) => e.title)
    expect(off).not.toContain('Started exporting to the grid')
    const on = todayTimeline({ hourly: hourly(fullDay()), kind: 'on_grid', now: NOW }).map((e) => e.title)
    expect(on).not.toContain('Battery started charging')
    expect(on).not.toContain('Battery began powering the home')
  })

  it('reports gaps and never claims a start right after missing data', () => {
    const buckets = fullDay().filter((_, h) => h >= 9 && h !== 14 && h !== 15)
    const events = todayTimeline({ hourly: hourly(buckets), kind: 'hybrid', now: NOW })
    const titles = events.map((e) => `${e.time} ${e.title}`)
    expect(titles).toContain('09:00 Readings start')
    expect(titles).toContain('14:00 No data')
    // Last bucket is 19:00–20:00 and it is 20:00 now: not stale yet.
    expect(titles.some((t) => t.endsWith('No data since'))).toBe(false)
    expect(titles).not.toContain('09:00 Solar started generating')
    expect(titles).not.toContain('09:00 Battery started charging')
    expect(events.find((e) => e.title === 'No data')!.detail).toBe('Gap until 16:00')
  })

  it('flags stale data an hour after the last bucket', () => {
    const buckets = fullDay().slice(0, 15) // ends 15:00
    const titles = todayTimeline({ hourly: hourly(buckets), kind: 'off_grid', now: NOW }).map(
      (e) => `${e.time} ${e.title}`,
    )
    expect(titles).toContain('15:00 No data since')
  })

  it('ignores empty buckets, handles no data, and adds only today’s notifications', () => {
    expect(todayTimeline({ hourly: undefined, kind: 'hybrid', now: NOW })).toEqual([])
    expect(
      todayTimeline({ hourly: hourly([bucket(3, { reading_count: 0 })]), kind: 'hybrid', now: NOW }),
    ).toEqual([])
    const note = (id: string, created_at: string) =>
      ({ id, title: `Alert ${id}`, body: '', created_at }) as unknown as Notification
    const events = todayTimeline({
      hourly: hourly([]),
      kind: 'hybrid',
      now: NOW,
      notifications: [note('a', '2026-11-29T04:00:00Z'), note('b', '2026-11-28T04:00:00Z')],
    })
    expect(events).toEqual([
      { at: Date.parse('2026-11-29T04:00:00Z'), time: '09:30', title: 'Alert a', tone: 'alert' },
    ])
  })
})

describe('systemHealth', () => {
  const reading = (over: Partial<{ status: string; available: boolean; fault: string | null; valid: boolean }> = {}) => ({
    grid: { status: over.status ?? 'available', available: over.available },
    battery: { fault_code: over.fault ?? null },
    energy_balance_valid: over.valid ?? true,
  })
  const fresh = { state: 'live' as const, label: 'Live' }

  it('is healthy and pulsing only with fresh data and nothing wrong', () => {
    expect(systemHealth({ freshness: fresh, live: reading(), kind: 'hybrid' })).toEqual({
      tone: 'green',
      label: 'System healthy',
      pulse: true,
    })
  })
  it('never calls old data healthy', () => {
    expect(
      systemHealth({ freshness: { state: 'stale', label: 'Data 7 min old' }, live: reading(), kind: 'hybrid' }),
    ).toEqual({ tone: 'orange', label: 'Data 7 min old', pulse: false })
    expect(
      systemHealth({ freshness: { state: 'offline', label: 'Offline · last data 09:14' }, live: reading(), kind: null }),
    ).toMatchObject({ tone: 'red', pulse: false })
    expect(systemHealth({ freshness: { state: 'waiting', label: '' }, live: reading(), kind: null })).toBeNull()
    expect(systemHealth({ freshness: fresh, live: undefined, kind: null })).toBeNull()
  })
  it('reports a grid outage from grid.available (and the status text for older payloads)', () => {
    expect(systemHealth({ freshness: fresh, live: reading({ available: false }), kind: 'on_grid' })).toMatchObject({
      tone: 'red',
      label: 'Grid outage',
    })
    expect(systemHealth({ freshness: fresh, live: reading({ status: 'islanded' }), kind: 'hybrid' })?.label).toBe(
      'Grid outage',
    )
  })
  it('flags a battery fault and readings that do not add up', () => {
    expect(systemHealth({ freshness: fresh, live: reading({ fault: 'E12' }), kind: 'hybrid' })?.label).toBe(
      'Battery needs attention',
    )
    expect(systemHealth({ freshness: fresh, live: reading({ valid: false }), kind: 'hybrid' })?.tone).toBe('orange')
  })
})

describe('homeGreeting', () => {
  it('uses the home clock, not the browser clock', () => {
    // 14:30Z is 20:00 in Kolkata but 06:30 (next day) in Auckland.
    expect(homeGreeting('Asha Rao', NOW, 'Asia/Kolkata')).toBe('Good evening, Asha.')
    expect(homeGreeting('Asha', NOW, 'Pacific/Auckland')).toBe('Good morning, Asha.')
  })
  it('handles a missing or blank name', () => {
    expect(homeGreeting('', NOW, TZ)).toBe('Good evening.')
    expect(homeGreeting('   ', NOW, TZ)).toBe('Good evening.')
    expect(homeGreeting(undefined, NOW, TZ)).toBe('Good evening.')
  })
})

describe('batteryOutlook with values the inverter does not report', () => {
  const unreported = (over: { charge?: number; discharge?: number; load?: number }) => {
    const reading = live(over)
    return { ...reading, battery: { ...reading.battery, energy_available_kwh: null, soc_percent: null } }
  }

  it('is unknown (no "At the reserve", no "Holding 0 kWh") when neither stored energy nor level is reported', () => {
    for (const reading of [unreported({ discharge: 1 }), unreported({ charge: 2 }), unreported({ load: 1 })]) {
      const o = batteryOutlook(reading, battery, NOW, TZ)
      expect(o).toEqual({ kind: 'unknown' })
      expect(batteryOutlookText(o)).toBeNull()
    }
  })

  it('uses the reported level when only the stored energy is missing', () => {
    const reading = live({ load: 1 })
    const o = batteryOutlook(
      { ...reading, battery: { ...reading.battery, energy_available_kwh: null, soc_percent: 60 } },
      battery,
      NOW,
      TZ,
    )
    expect(batteryOutlookText(o)).toBe('Holding 4.00 kWh above the 20% reserve')
  })
})
