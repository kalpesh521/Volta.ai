import { describe, expect, it } from 'vitest'
import type { LiveEnergy } from '@/api/endpoints/energy'
import {
  backupHoursAboveReserve,
  batteryFlow,
  clockAfter,
  formatDuration,
  formatKwh,
  gridFlow,
  hoursToFull,
  storedKwh,
  systemKind,
} from './systemView'

const live = (over: {
  load?: number
  charge?: number
  discharge?: number
  stored?: number
  imp?: number
  exp?: number
  status?: string
}): LiveEnergy =>
  ({
    household_id: 'h',
    timestamp: '2026-11-29T14:00:00Z',
    data_source: 'test',
    data_quality: 'good',
    solar: { power_kw: 0, energy_today_kwh: 0, energy_total_kwh: 0, energy_interval_kwh: 0 },
    load: {
      power_kw: over.load ?? 1,
      consumption_today_kwh: 0,
      consumption_total_kwh: 0,
      consumption_interval_kwh: 0,
    },
    battery: {
      soc_percent: 0,
      soh_percent: 100,
      charge_power_kw: over.charge ?? 0,
      discharge_power_kw: over.discharge ?? 0,
      energy_available_kwh: over.stored ?? 0,
      status: 'ok',
      temperature_c: null,
      fault_code: null,
    },
    grid: {
      status: over.status ?? 'available',
      import_power_kw: over.imp ?? 0,
      export_power_kw: over.exp ?? 0,
      total_import_kwh: 0,
      total_export_kwh: 0,
      voltage_v: null,
    },
  }) as unknown as LiveEnergy

const battery = { battery_present: true, battery_capacity_kwh: 10, battery_minimum_soc_percent: 20 }

describe('systemKind', () => {
  it('uses the profile flags first', () => {
    expect(systemKind({ system_type: 'On-grid', grid_available: true, battery_present: true })).toBe('hybrid')
    expect(systemKind({ system_type: 'Hybrid', grid_available: false, battery_present: true })).toBe(
      'off_grid',
    )
    expect(systemKind({ system_type: 'Off-grid', grid_available: true, battery_present: false })).toBe(
      'on_grid',
    )
  })
  it('falls back to the stored label and handles missing profiles', () => {
    expect(systemKind({ system_type: 'Off-grid', grid_available: false, battery_present: false })).toBe(
      'off_grid',
    )
    expect(systemKind(null)).toBeNull()
  })
})

describe('flows', () => {
  it('describes the battery in words with a positive magnitude', () => {
    expect(batteryFlow(live({ discharge: 0.97 }))).toEqual({ state: 'discharging', powerKw: 0.97 })
    expect(batteryFlow(live({ charge: 1.2 }))).toEqual({ state: 'charging', powerKw: 1.2 })
    expect(batteryFlow(live({ charge: 0.02 })).state).toBe('idle')
  })
  it('never shows grid flow for an off-grid home', () => {
    expect(gridFlow(live({ imp: 2 }), 'off_grid').state).toBe('not_connected')
    expect(gridFlow(live({ status: 'off_grid' }), 'hybrid').state).toBe('not_connected')
  })
  it('reports outage, import and export', () => {
    expect(gridFlow(live({ status: 'outage', imp: 1 }), 'hybrid').state).toBe('outage')
    expect(gridFlow(live({ imp: 1.5, exp: 0.2 }), 'on_grid')).toEqual({ state: 'importing', powerKw: 1.3 })
    expect(gridFlow(live({ exp: 1.52 }), 'on_grid')).toEqual({ state: 'exporting', powerKw: 1.52 })
  })
})

describe('battery time', () => {
  it('subtracts the reserve from the total stored energy', () => {
    // 9.1 kWh stored, 2 kWh reserve → 7.1 kWh usable at 0.97 kW ≈ 7.32 h
    expect(backupHoursAboveReserve(live({ stored: 9.1, load: 0.97 }), battery)).toBeCloseTo(7.1 / 0.97, 5)
    expect(backupHoursAboveReserve(live({ stored: 1.5, load: 1 }), battery)).toBe(0)
  })
  it('refuses to guess without a battery profile', () => {
    expect(backupHoursAboveReserve(live({ stored: 5 }), null)).toBeNull()
    expect(backupHoursAboveReserve(live({ stored: 5 }), { ...battery, battery_present: false })).toBeNull()
  })
  it('estimates time to full only while charging', () => {
    expect(hoursToFull(live({ stored: 7, charge: 1.5 }), battery)).toBeCloseTo(2, 5)
    expect(hoursToFull(live({ stored: 7, discharge: 1 }), battery)).toBeNull()
  })
})

describe('formatting', () => {
  it('formats durations without a 60-minute remainder', () => {
    expect(formatDuration(1.9999)).toBe('2 h 00 m')
    expect(formatDuration(0.75)).toBe('45 m')
    expect(formatDuration(null)).toBe('—')
  })
  it('formats energy and clock times', () => {
    expect(formatKwh(5.244)).toBe('5.24 kWh')
    expect(formatKwh(21.44)).toBe('21.4 kWh')
    expect(clockAfter(2, new Date('2026-11-29T14:00:00Z'), 'Asia/Kolkata')).toBe('21:30')
  })
})

describe('battery values the inverter does not report (null)', () => {
  const profile = { battery_present: true, battery_capacity_kwh: 10, battery_minimum_soc_percent: 20 }
  const unreported = (over: { charge?: number; discharge?: number; soc?: number | null }) => {
    const reading = live({ charge: over.charge, discharge: over.discharge })
    return {
      ...reading,
      battery: { ...reading.battery, energy_available_kwh: null, soh_percent: null, soc_percent: over.soc ?? null },
    }
  }

  it('storedKwh never turns null into 0: inverter figure, else level × capacity, else null', () => {
    expect(storedKwh({ energy_available_kwh: 4, soc_percent: null }, 10)).toBe(4)
    expect(storedKwh({ energy_available_kwh: null, soc_percent: 60 }, 10)).toBe(6)
    expect(storedKwh({ energy_available_kwh: null, soc_percent: null }, 10)).toBeNull()
    expect(storedKwh({ energy_available_kwh: null, soc_percent: 60 }, 0)).toBeNull()
  })

  it('gives no backup or time-to-full estimate instead of "0 h"', () => {
    expect(backupHoursAboveReserve(unreported({ discharge: 1 }), profile)).toBeNull()
    expect(hoursToFull(unreported({ charge: 2 }), profile)).toBeNull()
  })

  it('falls back to the reported level when only the stored energy is missing', () => {
    expect(backupHoursAboveReserve(unreported({ discharge: 1, soc: 60 }), profile)).toBeCloseTo(4)
  })

  it('still reports the battery direction from its power, which most inverters do send', () => {
    expect(batteryFlow(unreported({ charge: 1.5 }))).toEqual({ state: 'charging', powerKw: 1.5 })
  })
})
