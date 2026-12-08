import { z } from 'zod'
import type { TariffPreset } from '@/api/endpoints/billing'
import {
  BILLING_CYCLES,
  DUTY_BASES,
  FIXED_CHARGE_BASES,
  SETTLEMENT_MODES,
  type GridConfig,
  type GridStepIn,
  type MeterType,
  type SettlementMode,
} from '@/api/endpoints/onboarding'

/** A number input: accepts numbers or numeric strings (older API responses), rejects blanks. */
const num = (message: string) =>
  z.preprocess(
    (v) => (v === '' || v === null || v === undefined || (typeof v === 'number' && Number.isNaN(v)) ? undefined : v),
    z.coerce.number({ error: message }),
  )
/** An optional number input: blank becomes null. */
const optionalNum = z.preprocess(
  (v) => (v === '' || v === null || v === undefined || (typeof v === 'number' && Number.isNaN(v)) ? null : v),
  z.coerce.number().nullable(),
)
const HHMM = /^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$/

export const tariffSchema = z.object({
  preset: z.string(),
  discom: z.string().max(100),
  settlement_mode: z.enum(SETTLEMENT_MODES),
  sanctioned_load_kw: num('Enter your sanctioned load')
    .pipe(z.number().min(0.5, 'At least 0.5 kW').max(100, 'At most 100 kW')),
  energy_charge_inr_per_kwh: num('Enter the energy charge').pipe(z.number().min(0).max(25, 'At most ₹25 a unit')),
  export_credit_inr_per_kwh: num('Enter the export rate').pipe(z.number().min(0).max(25, 'At most ₹25 a unit')),
  surplus_settlement_inr_per_kwh: optionalNum.pipe(z.number().min(0).max(10, 'At most ₹10 a unit').nullable()),
  use_slabs: z.boolean(),
  slabs: z.array(
    z.object({
      upto_kwh: optionalNum.pipe(z.number().positive('Must be above 0').nullable()),
      rate: num('Enter a rate').pipe(z.number().min(0).max(25, 'At most ₹25 a unit')),
    }),
  ),
  fixed_charge_inr: optionalNum.pipe(z.number().min(0).max(5000).nullable()),
  fixed_charge_basis: z.enum(FIXED_CHARGE_BASES),
  electricity_duty_pct: optionalNum.pipe(z.number().min(0).max(30, 'At most 30%').nullable()),
  duty_on: z.enum(DUTY_BASES),
  fac_inr_per_kwh: optionalNum.pipe(z.number().min(-5).max(5).nullable()),
  use_tod: z.boolean(),
  tod_windows: z.array(
    z.object({
      label: z.string().trim().min(1, 'Name the window').max(32),
      start: z.string().regex(HHMM, 'Use HH:MM'),
      end: z.string().regex(HHMM, 'Use HH:MM'),
      adjust_inr_per_kwh: num('Enter the adjustment').pipe(z.number().min(-25).max(25)),
    }),
  ),
  billing_cycle: z.enum(BILLING_CYCLES),
})

export type TariffFormInput = z.input<typeof tariffSchema>
export type TariffFormValues = z.output<typeof tariffSchema>

export const SETTLEMENT_LABELS: Record<SettlementMode, { label: string; description: string }> = {
  net_metering: { label: 'Net metering', description: 'Exports offset imports unit for unit' },
  net_billing: { label: 'Net billing', description: 'Exports paid at the export rate' },
  gross_metering: { label: 'Gross metering', description: 'All solar sold, all use bought' },
  no_export: { label: 'No export', description: 'Surplus solar earns nothing' },
}

const METER_FOR: Record<SettlementMode, MeterType> = {
  net_metering: 'Net metering',
  net_billing: 'Net metering',
  gross_metering: 'Gross metering',
  no_export: 'No export',
}

const DEFAULT_SLABS = [
  { upto_kwh: 100, rate: 0 },
  { upto_kwh: null, rate: 0 },
]
const DEFAULT_WINDOWS = [
  { label: 'Solar hours', start: '09:00', end: '17:00', adjust_inr_per_kwh: -0.8 },
  { label: 'Evening peak', start: '18:00', end: '22:00', adjust_inr_per_kwh: 1 },
]

export function formFromGrid(grid: GridConfig): TariffFormValues {
  return {
    preset: grid.tariff_preset ?? '',
    discom: grid.discom ?? '',
    settlement_mode: grid.settlement_mode,
    sanctioned_load_kw: Number(grid.sanctioned_load_kw),
    energy_charge_inr_per_kwh: Number(grid.energy_charge_inr_per_kwh),
    export_credit_inr_per_kwh: Number(grid.export_credit_inr_per_kwh),
    surplus_settlement_inr_per_kwh: grid.surplus_settlement_inr_per_kwh,
    use_slabs: Boolean(grid.slabs?.length),
    slabs: grid.slabs?.length ? grid.slabs : DEFAULT_SLABS.map((s) => ({ ...s, rate: Number(grid.energy_charge_inr_per_kwh) })),
    fixed_charge_inr: grid.fixed_charge_inr,
    fixed_charge_basis: grid.fixed_charge_basis ?? 'per_month',
    electricity_duty_pct: grid.electricity_duty_pct,
    duty_on: grid.duty_on ?? 'energy',
    fac_inr_per_kwh: grid.fac_inr_per_kwh,
    use_tod: Boolean(grid.tod_windows?.length),
    tod_windows: grid.tod_windows?.length ? grid.tod_windows : DEFAULT_WINDOWS,
    billing_cycle: grid.billing_cycle,
  }
}

/** Pre-fill from a DISCOM preset, keeping what only the home knows (sanctioned load). */
export function formFromPreset(preset: TariffPreset, current: TariffFormValues): TariffFormValues {
  const v = preset.values
  return {
    ...current,
    preset: preset.id,
    discom: v.discom === 'generic' ? current.discom : v.discom,
    settlement_mode: v.settlement_mode ?? current.settlement_mode,
    energy_charge_inr_per_kwh: v.energy_charge_inr_per_kwh,
    export_credit_inr_per_kwh: v.export_credit_inr_per_kwh,
    surplus_settlement_inr_per_kwh: v.surplus_settlement_inr_per_kwh ?? null,
    use_slabs: Boolean(v.slabs?.length),
    slabs: v.slabs?.length ? v.slabs : current.slabs,
    fixed_charge_inr: v.fixed_charge_inr ?? null,
    fixed_charge_basis: v.fixed_charge_basis ?? 'per_month',
    electricity_duty_pct: v.electricity_duty_pct ?? null,
    duty_on: v.duty_on ?? 'energy',
    fac_inr_per_kwh: v.fac_inr_per_kwh ?? null,
    use_tod: Boolean(v.tod_windows?.length),
    tod_windows: v.tod_windows?.length ? v.tod_windows : current.tod_windows,
    billing_cycle: v.billing_cycle ?? 'monthly',
  }
}

/** The PUT /onboarding/grid body. Every detail field is sent, so switching slabs or ToD off clears them. */
export function gridBodyFromForm(values: TariffFormValues, tariffType: GridStepIn['tariff_type']): GridStepIn {
  const slabs = values.use_slabs ? values.slabs.map((s, i, all) => ({ ...s, upto_kwh: i === all.length - 1 ? null : s.upto_kwh })) : null
  return {
    meter_type: METER_FOR[values.settlement_mode],
    settlement_mode: values.settlement_mode,
    sanctioned_load_kw: values.sanctioned_load_kw,
    tariff_type: tariffType,
    discom: values.discom.trim() || null,
    energy_charge_inr_per_kwh: values.energy_charge_inr_per_kwh,
    export_credit_inr_per_kwh: values.export_credit_inr_per_kwh,
    surplus_settlement_inr_per_kwh: values.settlement_mode === 'net_metering' ? values.surplus_settlement_inr_per_kwh : null,
    slabs,
    fixed_charge_inr: values.fixed_charge_inr,
    fixed_charge_basis: values.fixed_charge_inr == null ? null : values.fixed_charge_basis,
    electricity_duty_pct: values.electricity_duty_pct,
    duty_on: values.duty_on,
    fac_inr_per_kwh: values.fac_inr_per_kwh,
    tod_windows: values.use_tod ? values.tod_windows : null,
    billing_cycle: values.billing_cycle,
    tariff_preset: values.preset || null,
  }
}

const minutes = (hhmm: string) => {
  const [h = 0, m = 0] = hhmm.split(':').map(Number)
  return h * 60 + m
}

/** [start, end) minute spans of a window within one day (a window across midnight gives two). */
export function windowSpans(start: string, end: string): [number, number][] {
  const s = minutes(start)
  const e = minutes(end)
  if (s === e) return []
  return s < e ? [[s, e]] : [[s, 1440], ...(e > 0 ? ([[0, e]] as [number, number][]) : [])]
}

/** Problems that block saving (the server checks the same rules). */
export function tariffProblems(values: TariffFormValues): string[] {
  const problems: string[] = []
  if (values.use_slabs) {
    const limits = values.slabs.slice(0, -1).map((s) => s.upto_kwh)
    if (values.slabs.length < 2) problems.push('Add at least two slabs, or switch slabs off for a flat rate.')
    if (limits.some((l) => l == null)) problems.push('Every slab except the last needs an upper limit.')
    else if (limits.some((l, i) => i > 0 && (l as number) <= (limits[i - 1] as number)))
      problems.push('Each slab limit must be higher than the one before it.')
  }
  if (values.use_tod) {
    const spans: [number, number, string][] = []
    for (const w of values.tod_windows) {
      if (w.start === w.end) problems.push(`"${w.label}" starts and ends at the same time.`)
      for (const [s, e] of windowSpans(w.start, w.end)) {
        if (spans.some(([a, b]) => s < b && a < e)) problems.push(`"${w.label}" overlaps another window.`)
        spans.push([s, e, w.label])
      }
    }
  }
  return [...new Set(problems)]
}

/** Friendly heads-ups that do not block saving. */
export function tariffWarnings(values: TariffFormValues): string[] {
  const out: string[] = []
  const paysExport = values.settlement_mode === 'net_billing' || values.settlement_mode === 'gross_metering'
  if (paysExport && values.export_credit_inr_per_kwh > values.energy_charge_inr_per_kwh)
    out.push('Your export rate is higher than your energy charge. That is unusual: check both against your bill.')
  if (values.use_tod) {
    const covered = values.tod_windows.flatMap((w) => windowSpans(w.start, w.end)).reduce((t, [s, e]) => t + (e - s), 0)
    if (covered < 1440) out.push('Hours outside your windows are billed at the normal rate.')
  }
  return out
}
