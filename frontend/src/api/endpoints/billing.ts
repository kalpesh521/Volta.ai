import { request } from '../http'
import type { TariffDetail } from './onboarding'

export type WhatIfIn = {
  added_kwp: number
  added_battery_kwh: number
  apply_subsidy: boolean
  /** Price on a DISCOM preset instead of the home's own tariff. */
  tariff_preset?: string | null
}

export type CashFlowYear = {
  year: number
  savings_inr: number
  costs_inr: number
  net_inr: number
  cumulative_inr: number
}

export type WhatIfResult = {
  household_id: string
  tariff_label: string
  existing_kwp: number
  existing_battery_kwh: number
  sanctioned_load_kw: number | null
  monthly_load_kwh: number
  yield_kwh_per_kwp_year: number
  current_monthly_bill_inr: number
  new_monthly_bill_inr: number
  minimum_monthly_bill_inr: number
  current_export_income_month_inr: number
  new_export_income_month_inr: number
  monthly_savings_inr: number
  yearly_savings_inr: number
  panel_savings_year1_inr: number
  battery_savings_year1_inr: number
  added_generation_kwh_year: number
  marginal_self_use_percent: number | null
  panel_cost_inr: number
  subsidy_inr: number
  battery_cost_inr: number
  inverter_upgrade_inr: number
  net_cost_inr: number
  panel_payback_years: number | null
  battery_payback_years: number | null
  payback_years: number | null
  npv_inr: number
  irr_percent: number | null
  cash_flow: CashFlowYear[]
  assumptions: string[]
  warnings: string[]
  tariff_verified: boolean
}

export type BillCheckStatus = 'ok' | 'review' | 'not_enough_data' | 'unreadable' | 'no_tariff'

export type BillCheck = {
  document_id: string
  household_id: string | null
  status: BillCheckStatus
  flagged: boolean
  message: string
  bill_amount_inr: number | null
  expected_amount_inr: number | null
  difference_inr: number | null
  threshold_inr: number | null
  period_from: string | null
  period_to: string | null
  period_days: number | null
  days_with_data: number | null
  meter_import_kwh: number | null
  meter_export_kwh: number | null
  bill_import_kwh: number | null
  bill_export_kwh: number | null
  bill_units_kwh: number | null
  expected_lines: { label: string; amount_inr: number; units_kwh: number | null; rate: number | null }[]
  explanations: string[]
  tariff_verified: boolean
}

export type TariffPreset = {
  id: string
  label: string
  discom: string
  source: string
  verified: boolean
  values: TariffDetail & { discom: string; energy_charge_inr_per_kwh: number; export_credit_inr_per_kwh: number }
}

export const billingApi = {
  whatIf: (body: WhatIfIn, householdId?: string | null) =>
    request<WhatIfResult>('/energy/me/what-if', {
      method: 'POST',
      body,
      query: householdId ? { household_id: householdId } : undefined,
    }),
  billCheck: (documentId: string) => request<BillCheck>(`/bills/${encodeURIComponent(documentId)}/check`),
  presets: () => request<TariffPreset[]>('/tariffs/presets'),
}
