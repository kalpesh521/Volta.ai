export type WhatIfInput = {
  addedKw: number
  addedBatteryKwh?: number
  tariffPerUnit?: number
  exportCreditPerUnit?: number
}

export type WhatIfResult = {
  yearlySavings: number
  installCost: number
  paybackYears: number | null
}

const UNITS_PER_KW_YEAR = 1400
const SELF_USE_SHARE = 0.65
const COST_PER_KW = 52000
const COST_PER_BATTERY_KWH = 28000
const BATTERY_SHIFT_UNITS_PER_KWH_YEAR = 220

export function simulateWhatIf({
  addedKw,
  addedBatteryKwh = 0,
  tariffPerUnit = 8.5,
  exportCreditPerUnit = 3.2,
}: WhatIfInput): WhatIfResult {
  const units = addedKw * UNITS_PER_KW_YEAR
  const solarSavings = units * (SELF_USE_SHARE * tariffPerUnit + (1 - SELF_USE_SHARE) * exportCreditPerUnit)
  const batterySavings =
    addedBatteryKwh * BATTERY_SHIFT_UNITS_PER_KWH_YEAR * (tariffPerUnit - exportCreditPerUnit)
  const yearlySavings = Math.round(solarSavings + batterySavings)
  const installCost = addedKw * COST_PER_KW + addedBatteryKwh * COST_PER_BATTERY_KWH
  const paybackYears = yearlySavings > 0 ? Math.round((installCost / yearlySavings) * 10) / 10 : null
  return { yearlySavings, installCost, paybackYears }
}
