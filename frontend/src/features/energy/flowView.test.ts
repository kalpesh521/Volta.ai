import { describe, expect, it } from 'vitest'
import type { HourlySummary, LiveEnergy } from '@/api/endpoints/energy'
import {
  applianceRows,
  buildPowerCurve,
  curveSegments,
  describeNetwork,
  flowStrokeWidth,
  isStale,
  latestMeasuredIndex,
  networkModel,
  niceAxis,
  peakHour,
  powerBalance,
  solarPercentOfCapacity,
  todayTotals,
  type HourlyBucketWithCoverage,
} from './flowView'

type LiveOver = {
  solar?: number
  load?: number
  charge?: number
  discharge?: number
  imp?: number
  exp?: number
  status?: string
  unserved?: number
  source?: string
  devices?: LiveEnergy['devices']
}

const live = (o: LiveOver = {}): LiveEnergy =>
  ({
    household_id: 'h',
    timestamp: '2026-11-29T06:30:00Z',
    data_source: o.source ?? 'simulator',
    data_quality: 'good',
    solar: { power_kw: o.solar ?? 0, energy_today_kwh: 0, energy_total_kwh: 0, energy_interval_kwh: 0 },
    load: {
      power_kw: o.load ?? 1,
      consumption_today_kwh: 0,
      consumption_total_kwh: 0,
      consumption_interval_kwh: 0,
    },
    battery: {
      soc_percent: 50,
      soh_percent: 98,
      charge_power_kw: o.charge ?? 0,
      discharge_power_kw: o.discharge ?? 0,
      energy_available_kwh: 5,
      status: 'ok',
      temperature_c: null,
      fault_code: null,
    },
    grid: {
      status: o.status ?? 'available',
      import_power_kw: o.imp ?? 0,
      export_power_kw: o.exp ?? 0,
      total_import_kwh: 9999,
      total_export_kwh: 8888,
      voltage_v: 231,
      frequency_hz: 50,
    },
    flows: {
      solar_to_home_kw: 0,
      solar_to_battery_kw: 0,
      solar_to_grid_kw: 0,
      battery_to_home_kw: 0,
      grid_to_home_kw: 0,
      unserved_load_kw: o.unserved ?? 0,
    },
    devices: o.devices ?? [],
    weather: null,
    location: null,
    energy_balance_status: 'ok',
    energy_balance_error_kw: 0,
    energy_balance_valid: true,
    scenario: null,
    warnings: [],
  }) as LiveEnergy

const bucket = (
  hourStart: string,
  over: Partial<HourlyBucketWithCoverage> = {},
): HourlyBucketWithCoverage => ({
  hour_start: hourStart,
  reading_count: 60,
  covered_minutes: 60,
  expected_minutes: 60,
  coverage_ratio: 1,
  solar_generation_kwh: 0,
  home_consumption_kwh: 0,
  grid_import_kwh: 0,
  grid_export_kwh: 0,
  battery_charge_kwh: 0,
  battery_discharge_kwh: 0,
  ...over,
})

// Asia/Kolkata local day 2026-11-29 starts at 2026-11-28T18:30Z.
const hourIso = (localHour: number) =>
  new Date(Date.UTC(2026, 10, 28, 18, 30) + localHour * 3_600_000).toISOString()

const summary = (buckets: HourlyBucketWithCoverage[]): HourlySummary => ({
  household_id: 'h',
  date: '2026-11-29',
  timezone: 'Asia/Kolkata',
  buckets,
})

describe('buildPowerCurve', () => {
  const now = new Date(hourIso(13)) // 13:00 local
  const at = new Date(now.getTime() + 20 * 60_000) // 13:20 local

  it('labels hours in the home zone and treats a full hour kWh as average kW', () => {
    const points = buildPowerCurve(summary([bucket(hourIso(12), { solar_generation_kwh: 3.2 })]), at)
    expect(points[0]).toMatchObject({ label: '12:00', status: 'measured', inProgress: false })
    expect(points[0]!.kw!.solar).toBeCloseTo(3.2)
  })

  it('shows hours without readings as gaps (null), and not-yet-started hours as future', () => {
    const points = buildPowerCurve(
      summary([
        bucket(hourIso(11), { reading_count: 0, covered_minutes: 0, coverage_ratio: 0 }),
        bucket(hourIso(14), {
          reading_count: 0,
          covered_minutes: 0,
          expected_minutes: 0,
          coverage_ratio: null,
        }),
      ]),
      at,
    )
    expect(points[0]).toMatchObject({ status: 'gap', kw: null })
    expect(points[1]).toMatchObject({ status: 'future', kw: null })
  })

  it('averages a running or patchy hour over its measured minutes and marks it partial', () => {
    const points = buildPowerCurve(
      summary([
        bucket(hourIso(10), { covered_minutes: 30, coverage_ratio: 0.5, home_consumption_kwh: 0.5 }),
        bucket(hourIso(13), {
          covered_minutes: 20,
          expected_minutes: 20,
          coverage_ratio: 1,
          solar_generation_kwh: 1,
        }),
      ]),
      at,
    )
    expect(points[0]).toMatchObject({ status: 'partial', inProgress: false })
    expect(points[0]!.kw!.home).toBeCloseTo(1) // 0.5 kWh over 30 min = 1 kW
    expect(points[1]).toMatchObject({ status: 'partial', inProgress: true })
    expect(points[1]!.kw!.solar).toBeCloseTo(3) // 1 kWh over 20 min = 3 kW, not a false dip to 1 kW
    expect(points[1]!.kwh.solar).toBe(1)
  })

  it('works with older responses that have no coverage fields', () => {
    const legacy = { ...bucket(hourIso(9), { solar_generation_kwh: 2 }) }
    delete legacy.covered_minutes
    delete legacy.expected_minutes
    delete legacy.coverage_ratio
    const points = buildPowerCurve(summary([legacy]), at)
    expect(points[0]).toMatchObject({ status: 'measured', coverage: null })
    expect(points[0]!.kw!.solar).toBe(2)
  })

  it('returns nothing without data', () => {
    expect(buildPowerCurve(undefined)).toEqual([])
  })
})

describe('curve helpers', () => {
  const at = new Date(hourIso(16))
  const points = buildPowerCurve(
    summary([
      bucket(hourIso(10), { solar_generation_kwh: 2 }),
      bucket(hourIso(11), { solar_generation_kwh: 3.5 }),
      bucket(hourIso(12), { reading_count: 0, covered_minutes: 0, coverage_ratio: 0 }),
      bucket(hourIso(13), { solar_generation_kwh: 3 }),
      bucket(hourIso(14), { solar_generation_kwh: 1 }),
    ]),
    at,
  )

  it('splits series at gaps', () => {
    expect(curveSegments(points, 'solar').map((s) => s.map((p) => p.index))).toEqual([
      [0, 1],
      [3, 4],
    ])
  })

  it('finds the peak solar hour and its end label', () => {
    expect(peakHour(points)).toEqual({ label: '11:00', endLabel: '12:00', kw: 3.5, partial: false })
    expect(peakHour(points, 'gridImport')).toBeNull()
  })

  it('finds the latest hour with readings', () => {
    expect(latestMeasuredIndex(points)).toBe(4)
    expect(latestMeasuredIndex([])).toBeNull()
  })

  it('sums today grid import/export from hourly buckets, not the lifetime live counters', () => {
    const totals = todayTotals(
      summary([
        bucket(hourIso(1), { grid_import_kwh: 0.4 }),
        bucket(hourIso(12), { grid_export_kwh: 1.25, solar_generation_kwh: 3 }),
      ]),
    )
    expect(totals!.solar).toBeCloseTo(3)
    expect(totals!.gridImport).toBeCloseTo(0.4)
    expect(totals!.gridExport).toBeCloseTo(1.25)
    expect(totals!.readingCount).toBe(120)
    expect(todayTotals(null)).toBeNull()
  })

  it('builds a readable axis', () => {
    expect(niceAxis(3.7)).toEqual({ max: 4, ticks: [0, 1, 2, 3, 4] })
    expect(niceAxis(0.03).max).toBeGreaterThan(0)
    expect(niceAxis(7.2).ticks.at(-1)).toBe(niceAxis(7.2).max)
  })
})

describe('networkModel / describeNetwork', () => {
  it('hides the grid for off-grid homes and the battery for on-grid homes', () => {
    const offGrid = networkModel(live({ solar: 2, load: 1, charge: 1, status: 'off_grid' }), 'off_grid')
    expect(offGrid.grid).toBeNull()
    expect(offGrid.battery).toEqual({ state: 'charging', powerKw: 1 })
    const onGrid = networkModel(live({ load: 1, imp: 1 }), 'on_grid')
    expect(onGrid.battery).toBeNull()
    expect(onGrid.grid).toEqual({ state: 'importing', powerKw: 1 })
  })

  it('describes flows in words with positive kW, never a signed number', () => {
    const lines = describeNetwork(
      networkModel(live({ solar: 3.2, load: 1.1, charge: 1, exp: 1.1 }), 'hybrid'),
    )
    expect(lines).toEqual([
      'Solar is producing 3.20 kW.',
      'Your home is using 1.10 kW.',
      'The battery is charging at 1.00 kW.',
      'Exporting 1.10 kW to the grid.',
    ])
    expect(lines.join(' ')).not.toMatch(/-\d/)
    const night = describeNetwork(
      networkModel(live({ load: 0.97, discharge: 0.97, status: 'outage' }), 'hybrid'),
    )
    expect(night).toContain('The battery is discharging at 0.97 kW.')
    expect(night).toContain('The grid is down (outage).')
  })

  it('reports unmet demand', () => {
    const lines = describeNetwork(networkModel(live({ load: 2, unserved: 0.5 }), 'off_grid'))
    expect(lines.at(-1)).toBe('0.50 kW of demand is not being met.')
  })
})

describe('powerBalance', () => {
  it('balances a hybrid home exporting at noon', () => {
    const balance = powerBalance(live({ solar: 3.2, load: 1.1, charge: 1, exp: 1.1 }), 'hybrid')
    expect(balance.sourcesKw).toBeCloseTo(3.2)
    expect(balance.usesKw).toBeCloseTo(3.2)
    expect(balance.balanced).toBe(true)
    expect(balance.uses.map((r) => r.label)).toEqual(['Home', 'Battery charging', 'Grid export'])
  })

  it('has no grid terms for an off-grid home', () => {
    const balance = powerBalance(live({ load: 0.97, discharge: 0.97, status: 'off_grid' }), 'off_grid')
    expect(balance.sources.map((r) => r.label)).toEqual(['Solar', 'Battery discharge'])
    expect(balance.uses.map((r) => r.label)).toEqual(['Home', 'Battery charging'])
    expect(balance.balanced).toBe(true)
  })

  it('flags a real mismatch', () => {
    const balance = powerBalance(live({ solar: 3, load: 1 }), 'on_grid')
    expect(balance.differenceKw).toBeCloseTo(2)
    expect(balance.balanced).toBe(false)
  })
})

describe('small helpers', () => {
  it('scales stroke width with power', () => {
    expect(flowStrokeWidth(0, 5)).toBe(1.5)
    expect(flowStrokeWidth(5, 5)).toBe(6)
    expect(flowStrokeWidth(1, 5)).toBeGreaterThan(1.5)
    expect(flowStrokeWidth(1, 5)).toBeLessThan(flowStrokeWidth(3, 5))
  })

  it('gives solar output as a share of nameplate kWp', () => {
    expect(solarPercentOfCapacity(live({ solar: 2.5 }), { solar_capacity_kwp: 5 })).toBe(50)
    expect(solarPercentOfCapacity(live({ solar: 2.5 }), { solar_capacity_kwp: 0 })).toBeNull()
    expect(solarPercentOfCapacity(live({ solar: 2.5 }), null)).toBeNull()
  })

  it('detects stale readings with the same 30 s rule as the top-bar freshness badge', () => {
    const now = new Date('2026-11-29T06:40:00Z')
    expect(isStale('2026-11-29T06:39:40Z', now)).toBe(false)
    expect(isStale('2026-11-29T06:39:20Z', now)).toBe(true)
    expect(isStale('garbage', now)).toBe(true)
  })
})

describe('applianceRows', () => {
  const profile = {
    devices: [
      {
        device_id: 'wm',
        device_name: 'Washing machine',
        device_type: 'washer',
        rated_power_kw: 2,
        critical: false,
        controllable: true,
      },
      {
        device_id: 'fr',
        device_name: 'Refrigerator',
        device_type: 'fridge',
        rated_power_kw: 0.15,
        critical: true,
        controllable: false,
      },
    ],
  }
  const reading = (id: string, kw: number) =>
    ({
      device_id: id,
      device_name: id,
      device_type: 'x',
      rated_power_kw: 1,
      current_state: kw > 0 ? 'on' : 'off',
      current_power_kw: kw,
      energy_interval_kwh: 0,
      critical: false,
      controllable: true,
      device_priority: 0,
    }) as LiveEnergy['devices'][number]

  it('never claims a modelled device is off: simulator readings are "not metered"', () => {
    const rows = applianceRows(profile, live({ source: 'simulator', devices: [reading('fr', 0)] }))
    expect(rows.map((r) => r.name)).toEqual(['Refrigerator', 'Washing machine']) // critical first
    expect(rows.every((r) => r.state.kind === 'not_metered')).toBe(true)
    expect(rows[0]).toMatchObject({ critical: true, ratedKw: 0.15 })
  })

  it('shows the real state only for a measured reading of that exact device', () => {
    const rows = applianceRows(profile, live({ source: 'smart_plug', devices: [reading('wm', 1.8)] }))
    expect(rows.find((r) => r.id === 'wm')!.state).toEqual({ kind: 'metered', running: true, kw: 1.8 })
    expect(rows.find((r) => r.id === 'fr')!.state).toEqual({ kind: 'not_metered' })
  })

  it('is empty without a profile', () => {
    expect(applianceRows(null, live())).toEqual([])
  })
})
