import { describe, expect, it } from 'vitest'
import type { GridConfig } from '@/api/endpoints/onboarding'
import { energyTile, exportTile, keyTodWindow } from './billView'

const grid: GridConfig = {
  meter_type: 'Net metering',
  sanctioned_load_kw: 5,
  tariff_type: 'Flat rate',
  discom: null,
  energy_charge_inr_per_kwh: 8.5,
  export_credit_inr_per_kwh: 6.2,
  slabs: null,
  fixed_charge_inr: null,
  fixed_charge_basis: null,
  electricity_duty_pct: null,
  duty_on: null,
  fac_inr_per_kwh: null,
  tod_windows: null,
  settlement_mode: 'net_metering',
  surplus_settlement_inr_per_kwh: null,
  billing_cycle: 'monthly',
  tariff_preset: null,
}

describe('bill tiles', () => {
  it('labels the export tile by settlement mode', () => {
    expect(exportTile(grid)).toMatchObject({ label: 'Year-end surplus rate', value: '₹3.00' })
    expect(exportTile({ ...grid, settlement_mode: 'net_billing' })).toMatchObject({ label: 'Export rate', value: '₹6.20' })
    expect(exportTile({ ...grid, settlement_mode: 'gross_metering' }).label).toBe('Feed-in rate')
    expect(exportTile({ ...grid, settlement_mode: 'no_export' }).value).toBe('Not paid')
  })

  it('shows no ToD tile without windows, the peak when there is one, else the discount', () => {
    expect(keyTodWindow(grid)).toBeNull()
    const solar = { label: 'Solar hours', start: '09:00', end: '17:00', adjust_inr_per_kwh: -0.8 }
    const peak = { label: 'Peak', start: '18:00', end: '22:00', adjust_inr_per_kwh: 1.5 }
    expect(keyTodWindow({ ...grid, tod_windows: [solar, peak] })).toMatchObject({ title: 'Peak window', window: '18:00 to 22:00' })
    expect(keyTodWindow({ ...grid, tod_windows: [solar] })).toMatchObject({ title: 'Discount window', footer: 'Solar hours: −₹0.80/unit' })
  })

  it('headlines the first slab of a telescopic tariff', () => {
    const slabbed = { ...grid, slabs: [{ upto_kwh: 100, rate: 4 }, { upto_kwh: null, rate: 8 }] }
    expect(energyTile(slabbed)).toEqual({ value: '₹4.00', footer: 'First 100 units; 2 slabs' })
    expect(energyTile(grid).value).toBe('₹8.50')
  })
})
