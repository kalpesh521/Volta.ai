import { describe, expect, it } from 'vitest'
import type { DailySummary, HourlyBucket, HourlySummary, LiveEnergy } from '@/api/endpoints/energy'
import {
  GRID_FREQUENCY_RANGE_HZ,
  GRID_VOLTAGE_RANGE_V,
  anyMetered,
  anySimulated,
  applianceRows,
  applianceStatus,
  buildPowerCurve,
  curveSegments,
  describeNetworkParts,
  flowHealth,
  flowStrokeWidth,
  latestMeasuredIndex,
  rangeStatus,
  solarShareText,
  networkModel,
  niceAxis,
  peakHour,
  powerBalance,
  solarPercentOfCapacity,
  todayFromDaily,
  type NetworkModel,
} from './flowView'

type HourlyBucketWithCoverage = HourlyBucket
const describeNetwork = (model: NetworkModel) => describeNetworkParts(model).map((line) => line.text)

type LiveOver = {
  solar?: number
  load?: number
  charge?: number
  discharge?: number
  imp?: number
  exp?: number
  status?: string
  unserved?: number
  gridToBattery?: number
  curtailed?: number
  available?: boolean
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
      ...(o.available !== undefined ? { available: o.available } : {}),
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
      grid_to_battery_kw: o.gridToBattery ?? 0,
      solar_curtailed_kw: o.curtailed ?? 0,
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

  it('uses the summed tick intervals as measured minutes, so a 5-minute logger is not scaled up', () => {
    // A 5-minute logger: 12 ticks, 60 covered minutes (sum of intervals), 0.6 kWh → 0.6 kW, not 0.6 × 5.
    const points = buildPowerCurve(
      summary([bucket(hourIso(9), { reading_count: 12, covered_minutes: 60, home_consumption_kwh: 0.6 })]),
      at,
    )
    expect(points[0]!.kw!.home).toBeCloseTo(0.6)
    expect(points[0]!.status).toBe('measured')
  })

  it('nets battery and grid in the direction of the home', () => {
    const points = buildPowerCurve(
      summary([
        bucket(hourIso(11), { battery_charge_kwh: 1.5, battery_discharge_kwh: 0.5, grid_export_kwh: 2 }),
        bucket(hourIso(19), { battery_discharge_kwh: 1, grid_import_kwh: 0.25 }),
      ]),
      new Date(hourIso(23)),
    )
    expect(points[0]!.kw).toMatchObject({ battery: -1, grid: -2 })
    expect(points[1]!.kw).toMatchObject({ battery: 1, grid: 0.25 })
  })

  it('falls back to the elapsed minutes for an older running hour without coverage fields', () => {
    const legacy = { ...bucket(hourIso(13), { solar_generation_kwh: 1 }) }
    delete legacy.covered_minutes
    delete legacy.expected_minutes
    delete legacy.coverage_ratio
    const points = buildPowerCurve(summary([legacy]), at) // 20 minutes into the hour
    expect(points[0]!.kw!.solar).toBeCloseTo(3)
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
    expect(peakHour(points, 'grid')).toBeNull()
  })

  it('finds the latest hour with readings', () => {
    expect(latestMeasuredIndex(points)).toBe(4)
    expect(latestMeasuredIndex([])).toBeNull()
  })

  it('takes today from the same daily summary Overview reads, never the lifetime live counters', () => {
    const day = {
      reading_count: 120,
      solar_generation_kwh: 3,
      home_consumption_kwh: 2,
      grid_import_kwh: 0.4,
      grid_export_kwh: 1.25,
    } as DailySummary
    expect(todayFromDaily(day)).toEqual({ solar: 3, home: 2, gridImport: 0.4, gridExport: 1.25, readingCount: 120 })
    expect(todayFromDaily({ ...day, reading_count: 0 })).toBeNull()
    expect(todayFromDaily(null)).toBeNull()
  })

  it('builds a readable axis, below zero when net flows go negative', () => {
    expect(niceAxis(3.7)).toEqual({ min: 0, max: 4, ticks: [0, 1, 2, 3, 4] })
    expect(niceAxis(0.03).max).toBeGreaterThan(0)
    expect(niceAxis(7.2).ticks.at(-1)).toBe(niceAxis(7.2).max)
    const signed = niceAxis(3, 4, -1.2)
    expect(signed.min).toBeLessThanOrEqual(-1.2)
    expect(signed.ticks).toContain(0)
    expect(signed.ticks[0]).toBe(signed.min)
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

  it('hides battery and grid when the system type is unknown (profile failed), instead of guessing', () => {
    const model = networkModel(live({ solar: 1, charge: 1, imp: 1 }), null)
    expect(model.battery).toBeNull()
    expect(model.grid).toBeNull()
  })

  it('shows grid-to-battery charging and curtailment', () => {
    const model = networkModel(live({ load: 0.5, charge: 2, imp: 2.5, gridToBattery: 2, curtailed: 0.3 }), 'hybrid')
    expect(model.gridToBatteryKw).toBe(2)
    expect(model.curtailedKw).toBe(0.3)
    const lines = describeNetwork(model)
    expect(lines).toContain('The battery is charging at 2.00 kW, 2.00 kW of it from the grid.')
    expect(lines.some((line) => line.includes('0.30 kW of solar is being held back'))).toBe(true)
    expect(networkModel(live({ curtailed: 0.04 }), 'hybrid').curtailedKw).toBe(0)
  })

  it('treats grid.available=false as an outage whatever the status says', () => {
    expect(networkModel(live({ status: 'connected', available: false }), 'on_grid').grid?.state).toBe('outage')
    expect(networkModel(live({ status: 'islanded' }), 'on_grid').grid?.state).toBe('outage')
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

  it('puts the array share in context', () => {
    expect(solarShareText(62.4, 4)).toBe('62% of your 4.0 kWp array (a clear-sky peak is typically 75 to 80%)')
  })

  it('flags grid voltage outside 207–253 V and frequency outside 49.5–50.5 Hz', () => {
    expect(rangeStatus(230, GRID_VOLTAGE_RANGE_V)).toBe('ok')
    expect(rangeStatus(206, GRID_VOLTAGE_RANGE_V)).toBe('low')
    expect(rangeStatus(254, GRID_VOLTAGE_RANGE_V)).toBe('high')
    expect(rangeStatus(207, GRID_VOLTAGE_RANGE_V)).toBe('ok')
    expect(rangeStatus(null, GRID_VOLTAGE_RANGE_V)).toBeNull()
    expect(rangeStatus(49.4, GRID_FREQUENCY_RANGE_HZ)).toBe('low')
  })

  it('folds freshness and power balance into one header badge', () => {
    const live = { state: 'live' as const, label: 'Live' }
    expect(flowHealth(live, { balanced: true, differenceKw: 0 })).toEqual({
      tone: 'green',
      label: 'Live · readings add up',
    })
    expect(flowHealth(live, { balanced: false, differenceKw: -0.8 })).toEqual({
      tone: 'orange',
      label: 'Readings off by 0.80 kW',
    })
    expect(flowHealth(live, { balanced: false, differenceKw: 1 }, 0.5).tone).toBe('red')
    expect(flowHealth({ state: 'stale', label: 'Data 3 min old' }, { balanced: false, differenceKw: 2 })).toEqual({
      tone: 'orange',
      label: 'Data 3 min old',
    })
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

  it('shows simulator readings as simulated, with the state the simulator reports', () => {
    const rows = applianceRows(profile, live({ source: 'simulator', devices: [reading('fr', 0.15), reading('wm', 0)] }))
    expect(rows.map((r) => r.name)).toEqual(['Refrigerator', 'Washing machine']) // critical first
    expect(rows[0]).toMatchObject({ critical: true, ratedKw: 0.15 })
    expect(rows[0]!.state).toEqual({ kind: 'simulated', activity: 'on', running: true, kw: 0.15 })
    expect(rows[1]!.state).toEqual({ kind: 'simulated', activity: 'off', running: false, kw: 0 })
    expect(anySimulated(rows)).toBe(true)
    expect(anyMetered(rows)).toBe(false)
  })

  it('marks real per-device readings as metered and devices without a reading as "no reading"', () => {
    const rows = applianceRows(profile, live({ source: 'smart_plug', devices: [reading('wm', 1.8)] }))
    expect(rows.find((r) => r.id === 'wm')!.state).toEqual({ kind: 'metered', activity: 'on', running: true, kw: 1.8 })
    expect(rows.find((r) => r.id === 'fr')!.state).toEqual({ kind: 'not_metered' })
    expect(anyMetered(rows)).toBe(true)
    expect(anySimulated(rows)).toBe(false)
  })

  it('reads standby and device-specific states, falling back to the power draw', () => {
    const standby = { ...reading('wm', 0.002), current_state: 'standby' }
    const compressor = { ...reading('fr', 0.12), current_state: 'compressor_on' }
    const rows = applianceRows(profile, live({ source: 'simulator', devices: [standby, compressor] }))
    expect(rows.find((r) => r.id === 'wm')!.state).toMatchObject({ activity: 'standby', running: false })
    expect(rows.find((r) => r.id === 'fr')!.state).toMatchObject({ activity: 'on', running: true })
  })

  it('lists a device the live feed reports even if the profile does not', () => {
    const heater = { ...reading('wh', 2), device_name: 'Water heater', rated_power_kw: 3 }
    const rows = applianceRows(profile, live({ source: 'simulator', devices: [heater] }))
    expect(rows.map((r) => r.id)).toEqual(['fr', 'wh', 'wm'])
    expect(applianceRows(null, live({ source: 'simulator', devices: [heater] })).map((r) => r.name)).toEqual([
      'Water heater',
    ])
  })

  it('is empty with no profile and no live devices', () => {
    expect(applianceRows(null, live())).toEqual([])
    expect(applianceRows(null, null)).toEqual([])
  })

  it('words each status', () => {
    const kw = (v: number) => `${v} kW`
    expect(applianceStatus({ kind: 'not_metered' }, kw)).toBe('No reading')
    expect(applianceStatus({ kind: 'simulated', activity: 'on', running: true, kw: 2 }, kw)).toBe('On · 2 kW')
    expect(applianceStatus({ kind: 'simulated', activity: 'standby', running: false, kw: 0 }, kw)).toBe('Standby')
    expect(applianceStatus({ kind: 'metered', activity: 'off', running: false, kw: 0 }, kw)).toBe('Off')
  })
})

describe('a real inverter with partial data', () => {
  const partial = (o: LiveOver = {}): LiveEnergy => {
    const reading = live(o)
    return {
      ...reading,
      data_quality: 'partial',
      field_quality: { 'battery.soc_percent': 'missing', 'solar.power_kw': 'measured' },
      battery: { ...reading.battery, soc_percent: null, soh_percent: null, energy_available_kwh: null },
    }
  }

  it('still draws the battery from its reported power when the level is null', () => {
    const model = networkModel(partial({ solar: 3, load: 1, charge: 1.5, exp: 0.5 }), 'hybrid')
    expect(model.battery).toEqual({ state: 'charging', powerKw: 1.5 })
    expect(describeNetwork(model).join(' ')).not.toMatch(/0%|NaN/)
  })

  it('labels appliance readings from a connected inverter as metered, the simulator’s as simulated', () => {
    const devices: LiveEnergy['devices'] = [
      {
        device_id: 'pump',
        device_name: 'Pump',
        device_type: 'pump',
        rated_power_kw: 1,
        current_state: 'on',
        current_power_kw: 0.9,
        energy_interval_kwh: 0,
        critical: false,
        controllable: true,
        device_priority: 1,
      },
    ]
    expect(applianceRows(null, partial({ source: 'solaredge', devices }))[0]!.state.kind).toBe('metered')
    expect(applianceRows(null, partial({ source: 'simulator', devices }))[0]!.state.kind).toBe('simulated')
  })
})
