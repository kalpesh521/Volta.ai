import { describe, expect, it } from 'vitest'
import type { TariffPreset } from '@/api/endpoints/billing'
import type { GridConfig } from '@/api/endpoints/onboarding'
import {
  formFromGrid,
  formFromPreset,
  gridBodyFromForm,
  tariffProblems,
  tariffSchema,
  tariffWarnings,
  windowSpans,
} from './tariffForm'

const grid: GridConfig = {
  meter_type: 'Net metering',
  sanctioned_load_kw: 5,
  tariff_type: 'Flat rate',
  discom: 'MSEDCL',
  energy_charge_inr_per_kwh: 8.5,
  export_credit_inr_per_kwh: 3,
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

describe('tariffSchema', () => {
  it('accepts an untouched form even when the API sent numbers as strings', () => {
    const legacy = { ...formFromGrid(grid), sanctioned_load_kw: '5.00', energy_charge_inr_per_kwh: '8.50' }
    const parsed = tariffSchema.safeParse(legacy)
    expect(parsed.success).toBe(true)
    expect(parsed.data?.energy_charge_inr_per_kwh).toBe(8.5)
  })

  it('enforces the sanctioned-load and rate ranges', () => {
    const base = formFromGrid(grid)
    expect(tariffSchema.safeParse({ ...base, sanctioned_load_kw: 0.2 }).success).toBe(false)
    expect(tariffSchema.safeParse({ ...base, sanctioned_load_kw: 101 }).success).toBe(false)
    expect(tariffSchema.safeParse({ ...base, energy_charge_inr_per_kwh: 26 }).success).toBe(false)
    expect(tariffSchema.safeParse({ ...base, energy_charge_inr_per_kwh: '' }).success).toBe(false)
  })

  it('treats a blank optional field as null', () => {
    const parsed = tariffSchema.parse({ ...formFromGrid(grid), electricity_duty_pct: '' })
    expect(parsed.electricity_duty_pct).toBeNull()
  })
})

describe('gridBodyFromForm', () => {
  it('sends null for switched-off slabs and windows so the server clears them', () => {
    const body = gridBodyFromForm(formFromGrid(grid), 'Flat rate')
    expect(body.slabs).toBeNull()
    expect(body.tod_windows).toBeNull()
    expect(body.meter_type).toBe('Net metering')
  })

  it('opens the last slab and maps settlement to meter type', () => {
    const values = {
      ...formFromGrid(grid),
      settlement_mode: 'gross_metering' as const,
      use_slabs: true,
      slabs: [
        { upto_kwh: 100, rate: 4 },
        { upto_kwh: 300, rate: 6 },
      ],
    }
    const body = gridBodyFromForm(values, 'Slab-based')
    expect(body.slabs).toEqual([
      { upto_kwh: 100, rate: 4 },
      { upto_kwh: null, rate: 6 },
    ])
    expect(body.meter_type).toBe('Gross metering')
    expect(body.surplus_settlement_inr_per_kwh).toBeNull()
  })
})

describe('presets', () => {
  it('fills tariff values but keeps the sanctioned load', () => {
    const preset: TariffPreset = {
      id: 'msedcl-residential',
      label: 'MSEDCL',
      discom: 'MSEDCL',
      source: 'Illustrative',
      verified: false,
      values: {
        discom: 'MSEDCL',
        energy_charge_inr_per_kwh: 5.74,
        export_credit_inr_per_kwh: 0,
        slabs: [
          { upto_kwh: 100, rate: 5.74 },
          { upto_kwh: null, rate: 11.03 },
        ],
        fixed_charge_inr: 130,
        fixed_charge_basis: 'per_month',
        tod_windows: [{ label: 'Solar hours', start: '09:00', end: '17:00', adjust_inr_per_kwh: -0.8 }],
        settlement_mode: 'net_metering',
        billing_cycle: 'monthly',
      },
    }
    const next = formFromPreset(preset, { ...formFromGrid(grid), sanctioned_load_kw: 3 })
    expect(next.sanctioned_load_kw).toBe(3)
    expect(next.use_slabs && next.use_tod).toBe(true)
    expect(next.fixed_charge_inr).toBe(130)
    expect(next.preset).toBe('msedcl-residential')
  })
})

describe('validation helpers', () => {
  it('splits a window across midnight', () => {
    expect(windowSpans('22:00', '06:00')).toEqual([
      [1320, 1440],
      [0, 360],
    ])
  })

  it('finds overlapping windows and unordered slabs', () => {
    const values = {
      ...formFromGrid(grid),
      use_tod: true,
      tod_windows: [
        { label: 'Night', start: '22:00', end: '06:00', adjust_inr_per_kwh: -1 },
        { label: 'Early', start: '05:00', end: '07:00', adjust_inr_per_kwh: 1 },
      ],
      use_slabs: true,
      slabs: [
        { upto_kwh: 200, rate: 4 },
        { upto_kwh: 100, rate: 6 },
        { upto_kwh: null, rate: 8 },
      ],
    }
    const problems = tariffProblems(values)
    expect(problems.some((p) => p.includes('overlaps'))).toBe(true)
    expect(problems.some((p) => p.includes('higher than the one before'))).toBe(true)
    expect(tariffProblems(formFromGrid(grid))).toEqual([])
  })

  it('warns when the export rate beats the energy charge under net billing only', () => {
    const high = { ...formFromGrid(grid), export_credit_inr_per_kwh: 9 }
    expect(tariffWarnings(high)).toEqual([])
    expect(tariffWarnings({ ...high, settlement_mode: 'net_billing' })[0]).toMatch(/higher than your energy charge/)
  })
})
