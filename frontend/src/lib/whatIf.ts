import type { WhatIfIn, WhatIfResult } from '@/api/endpoints/billing'

/**
 * Display helpers for the what-if screen. All pricing happens on the server (`POST /energy/me/what-if`) on the
 * home's own tariff, location and load; nothing here estimates money.
 */

export const DEFAULT_WHAT_IF: WhatIfIn = { added_kwp: 2, added_battery_kwh: 0, apply_subsidy: false, tariff_preset: null }

/** "6.4 yrs", or a plain sentence when it never pays back inside the 25-year horizon. */
export function paybackLabel(years: number | null, added: boolean): string {
  if (!added) return '—'
  if (years === null) return 'Not within 25 years'
  return `${years.toFixed(1)} yrs`
}

/** Bars for today vs after the upgrade, scaled to the larger bill. */
export function billBars(result: Pick<WhatIfResult, 'current_monthly_bill_inr' | 'new_monthly_bill_inr'>) {
  const max = Math.max(result.current_monthly_bill_inr, result.new_monthly_bill_inr, 1)
  return [
    { label: 'Today', value: result.current_monthly_bill_inr, width: (result.current_monthly_bill_inr / max) * 100 },
    { label: 'After upgrade', value: result.new_monthly_bill_inr, width: (result.new_monthly_bill_inr / max) * 100 },
  ]
}

/** True when the request adds nothing, so the result is just today's bill. */
export const addsNothing = (input: WhatIfIn) => input.added_kwp <= 0 && input.added_battery_kwh <= 0

/** A battery that saves money only in some years, or loses it, is described honestly. */
export function batteryVerdict(result: Pick<WhatIfResult, 'battery_savings_year1_inr'>, addedBattery: number): string | null {
  if (addedBattery <= 0) return null
  if (result.battery_savings_year1_inr <= 0) return 'On your tariff the battery adds backup but does not lower the bill.'
  return null
}

// ---------------------------------------------------------------------------------------------------------------
// Public landing-page teaser only (signed-out visitors have no home or tariff). The signed-in What-if screen never
// uses this: it is priced on the server.

export type TeaserInput = { addedKw: number; tariffPerUnit?: number; exportCreditPerUnit?: number }
export type TeaserResult = { yearlySavings: number; installCost: number; paybackYears: number | null }

const TEASER_UNITS_PER_KW_YEAR = 1400
const TEASER_SELF_USE_SHARE = 0.5
const TEASER_COST_PER_KW = 52000

/** A rough, clearly illustrative figure for the marketing teaser. */
export function simulateWhatIf({ addedKw, tariffPerUnit = 8.5, exportCreditPerUnit = 3 }: TeaserInput): TeaserResult {
  const units = addedKw * TEASER_UNITS_PER_KW_YEAR
  const yearlySavings = Math.round(
    units * (TEASER_SELF_USE_SHARE * tariffPerUnit + (1 - TEASER_SELF_USE_SHARE) * exportCreditPerUnit),
  )
  const installCost = addedKw * TEASER_COST_PER_KW
  const paybackYears = yearlySavings > 0 ? Math.round((installCost / yearlySavings) * 10) / 10 : null
  return { yearlySavings, installCost, paybackYears }
}
