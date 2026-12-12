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

export type SettlementMode = 'net_metering' | 'net_billing' | 'gross_metering' | 'no_export'

/** One billing cycle (or the part of it Volta has meter history for). kWh = units. */
export type NetMeteringCycle = {
  start: string
  end: string
  import_kwh: number
  export_kwh: number
  /** Import minus export: positive means the home drew more than it sent. */
  net_kwh: number
  banked_kwh_in: number
  banked_kwh_out: number
  billed_kwh: number
  days: number
  days_with_data: number
}

/** Banked units (credit carried forward) for a net-metering home. Not applicable for other settlement modes. */
export type NetMetering = {
  household_id: string
  applicable: boolean
  reason: string | null
  settlement_mode: SettlementMode | null
  billing_cycle: 'monthly' | 'bimonthly' | null
  cycle: { start: string; end: string } | null
  this_cycle: NetMeteringCycle | null
  past_cycles: NetMeteringCycle[]
  banked_kwh_carried_in: number | null
  /** Banked units if this cycle's bill were made today. */
  banked_kwh_now: number | null
  settlement_rate_inr_per_kwh: number | null
  /** Estimate: banked units now x settlement rate. */
  value_at_settlement_inr: number | null
  value_is_estimate: boolean
  settlement_month: number | null
  settlement_year_start: string | null
  settlement_date: string | null
  /** The bank is counted from this day. */
  since: string | null
  /** False when units banked before `since` are unknown (meter history is limited). */
  opening_known: boolean | null
  coverage: { days_with_data: number; days: number } | null
  notes: string[]
  tariff_verified: boolean
  as_of: string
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
  netMetering: (householdId?: string | null) =>
    request<NetMetering>('/energy/me/net-metering', {
      query: householdId ? { household_id: householdId } : undefined,
    }),
}
