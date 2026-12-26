import { describe, expect, it } from 'vitest'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { availableSources, liveContextRows } from './context'

const live = (over: { charge?: number; discharge?: number; imp?: number; status?: string }): LiveEnergy =>
  ({
    solar: { power_kw: 2.5 },
    load: { power_kw: 0.84 },
    battery: {
      soc_percent: 76.4,
      charge_power_kw: over.charge ?? 0,
      discharge_power_kw: over.discharge ?? 0,
      energy_available_kwh: 7.6,
    },
    grid: { status: over.status ?? 'available', import_power_kw: over.imp ?? 0, export_power_kw: 0 },
  }) as unknown as LiveEnergy

const byLabel = (rows: { label: string; value: string; detail?: string }[]) =>
  Object.fromEntries(rows.map((r) => [r.label, r.detail ? `${r.value} · ${r.detail}` : r.value]))

describe('liveContextRows', () => {
  it('off-grid: no Grid row and no raw enum, battery state in words', () => {
    const rows = byLabel(liveContextRows(live({ charge: 1.2, status: 'off_grid' }), 'off_grid'))
    expect(rows.Grid).toBeUndefined()
    expect(Object.values(rows).join(' ')).not.toMatch(/off_grid/)
    expect(rows.Battery).toBe('76% · Charging 1.20 kW')
    expect(rows.Solar).toBe('2.50 kW')
    expect(rows['Home load']).toBe('0.84 kW')
  })

  it('on-grid without battery: grid in words, no battery row', () => {
    const rows = byLabel(liveContextRows(live({ imp: 0.6 }), 'on_grid'))
    expect(rows.Battery).toBeUndefined()
    expect(rows.Grid).toBe('Importing 0.60 kW')
  })

  it('hybrid: idle battery and idle grid read as Idle', () => {
    const rows = byLabel(liveContextRows(live({}), 'hybrid'))
    expect(rows.Battery).toBe('76% · Idle')
    expect(rows.Grid).toBe('Idle')
  })

  it('says "(estimated)" for values a connected inverter does not report directly', () => {
    const reading = {
      ...live({ discharge: 0.5, imp: 0.3 }),
      data_source: 'solaredge',
      field_quality: {
        solar_power_kw: 'measured',
        home_load_power_kw: 'derived',
        grid_import_power_kw: 'measured',
        grid_export_power_kw: 'measured',
        battery_charge_power_kw: 'derived',
        battery_discharge_power_kw: 'derived',
      },
    } as LiveEnergy
    const rows = byLabel(liveContextRows(reading, 'hybrid'))
    expect(rows['Home load']).toBe('0.84 kW (estimated)')
    expect(rows.Battery).toBe('76% · Discharging 0.50 kW (estimated)')
    expect(rows.Solar).toBe('2.50 kW')
    expect(rows.Grid).toBe('Importing 0.30 kW')
    // The same tags from the simulator are never shown.
    expect(byLabel(liveContextRows({ ...reading, data_source: 'simulator' }, 'hybrid'))['Home load']).toBe(
      '0.84 kW',
    )
  })

  it('shows nothing before the first live reading', () => {
    expect(liveContextRows(undefined, 'hybrid')).toEqual([])
  })
})

describe('availableSources', () => {
  const labels = (s: ReturnType<typeof availableSources>) => s.map((x) => x.label)

  it('never lists a weather forecast, and lists grid/tariff only for grid homes', () => {
    expect(labels(availableSources('off_grid', 0)).join()).not.toMatch(/weather|forecast|grid|tariff/i)
    expect(labels(availableSources('on_grid', 0))).toContain('Grid use and your tariff')
    expect(labels(availableSources('on_grid', 0))).not.toContain('Battery status and settings')
  })

  it('labels documents honestly', () => {
    expect(availableSources('hybrid', 0).find((s) => s.label === 'Your documents')).toEqual({
      label: 'Your documents',
      note: 'none uploaded yet',
      available: false,
    })
    expect(availableSources('hybrid', 2).find((s) => s.label === 'Your documents')?.available).toBe(true)
    expect(labels(availableSources('hybrid', null))).not.toContain('Your documents')
  })
})
