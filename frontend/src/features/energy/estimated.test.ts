import { describe, expect, it } from 'vitest'
import type { FieldQuality, LiveEnergy } from '@/api/endpoints/energy'
import { NO_ESTIMATES, estimatedFlags, flowsEstimated, hasFieldQuality, isEstimated } from './estimated'

const reading = (
  quality: Record<string, FieldQuality>,
  over: {
    source?: string
    status?: string
    charge?: number
    discharge?: number
    imp?: number
    exp?: number
  } = {},
) =>
  ({
    data_source: over.source ?? 'solaredge',
    field_quality: quality,
    battery: {
      status: over.status ?? 'idle',
      charge_power_kw: over.charge ?? 0,
      discharge_power_kw: over.discharge ?? 0,
    },
    grid: { import_power_kw: over.imp ?? 0, export_power_kw: over.exp ?? 0 },
  }) as unknown as LiveEnergy

const flows: Record<string, FieldQuality> = {
  solar_to_home_kw: 'derived',
  solar_to_battery_kw: 'derived',
  solar_to_grid_kw: 'derived',
  battery_to_home_kw: 'derived',
  grid_to_home_kw: 'derived',
  grid_to_battery_kw: 'derived',
}

describe('isEstimated', () => {
  it('marks only fields the backend tagged "derived"', () => {
    const live = reading({
      solar_power_kw: 'measured',
      home_load_power_kw: 'derived',
      battery_soc_percent: 'missing',
    })
    expect(isEstimated(live, 'home_load_power_kw')).toBe(true)
    expect(isEstimated(live, 'solar_power_kw')).toBe(false)
    expect(isEstimated(live, 'battery_soc_percent')).toBe(false)
    expect(isEstimated(live, 'grid_voltage_v')).toBe(false)
  })

  it('never marks simulator data, older payloads or an empty map', () => {
    const tags = { home_load_power_kw: 'derived' as const }
    expect(isEstimated(reading(tags, { source: 'simulator' }), 'home_load_power_kw')).toBe(false)
    expect(isEstimated(reading(tags, { source: '' }), 'home_load_power_kw')).toBe(false)
    expect(isEstimated(reading({}), 'home_load_power_kw')).toBe(false)
    expect(isEstimated({ data_source: 'fronius' }, 'home_load_power_kw')).toBe(false)
    expect(isEstimated(null, 'home_load_power_kw')).toBe(false)
    expect(hasFieldQuality(reading(tags))).toBe(true)
  })

  it('does not mark the zeros of a home without a battery', () => {
    const live = reading(
      { battery_charge_power_kw: 'derived', battery_soc_percent: 'derived' },
      { status: 'unavailable' },
    )
    expect(isEstimated(live, 'battery_charge_power_kw')).toBe(false)
    expect(isEstimated(live, 'battery_soc_percent')).toBe(false)
  })

  it('works out "today" totals: measured with a lifetime counter, else as estimated as their power', () => {
    const counter = reading({ home_load_power_kw: 'derived', home_consumption_total_kwh: 'measured' })
    expect(isEstimated(counter, 'home_consumption_today_kwh')).toBe(false)
    const noCounter = reading({ home_load_power_kw: 'derived', home_consumption_total_kwh: 'derived' })
    expect(isEstimated(noCounter, 'home_consumption_today_kwh')).toBe(true)
    const measuredPower = reading({ solar_power_kw: 'measured', solar_energy_total_kwh: 'derived' })
    expect(isEstimated(measuredPower, 'solar_energy_today_kwh')).toBe(false)
    expect(
      isEstimated(reading({ battery_discharge_power_kw: 'derived' }), 'battery_discharge_today_kwh'),
    ).toBe(true)
    // An explicit tag wins over the fallback.
    expect(
      isEstimated(
        reading({ grid_import_today_kwh: 'measured', grid_import_power_kw: 'derived' }),
        'grid_import_today_kwh',
      ),
    ).toBe(false)
  })

  it('knows when the flows are calculated', () => {
    expect(flowsEstimated(reading(flows))).toBe(true)
    expect(flowsEstimated(reading(flows, { source: 'simulator' }))).toBe(false)
    expect(flowsEstimated(reading({ solar_power_kw: 'measured' }))).toBe(false)
  })
})

describe('estimatedFlags', () => {
  it('maps displayed values to their fields, following the active battery and grid direction', () => {
    const quality: Record<string, FieldQuality> = {
      ...flows,
      solar_power_kw: 'measured',
      home_load_power_kw: 'measured',
      grid_import_power_kw: 'derived',
      grid_export_power_kw: 'measured',
      battery_charge_power_kw: 'measured',
      battery_discharge_power_kw: 'derived',
      battery_soc_percent: 'measured',
      battery_energy_available_kwh: 'derived',
    }
    const discharging = estimatedFlags(reading(quality, { discharge: 1.1, imp: 0.4 }))
    expect(discharging).toMatchObject({
      solarPower: false,
      homePower: false,
      batteryPower: true,
      gridPower: true,
      batteryLevel: false,
      batteryStored: true,
      gridImportToday: true,
      gridExportToday: false,
      batteryUsedToday: true,
      batteryChargedToday: false,
      flows: true,
    })
    const charging = estimatedFlags(reading(quality, { charge: 1.1, exp: 0.4 }))
    expect(charging.batteryPower).toBe(false)
    expect(charging.gridPower).toBe(false)
  })

  it('is all false for simulator data and before the first reading', () => {
    expect(estimatedFlags(reading({ home_load_power_kw: 'derived' }, { source: 'simulator' }))).toBe(
      NO_ESTIMATES,
    )
    expect(estimatedFlags(undefined)).toBe(NO_ESTIMATES)
  })
})
