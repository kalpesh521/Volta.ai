import { request, requestBlob } from '../http'

export type ReportSummary = {
  id: string
  kind: 'weekly' | 'monthly'
  period_key: string
  label: string
  period_start: string
  period_end: string
  unverified: boolean
  narration: string | null
  created_at: string
  generation_kwh: number | null
  consumption_kwh: number | null
  import_kwh: number | null
  export_kwh: number | null
  /** Share of the solar generated that was used at home (not self-sufficiency, which is share of use met by solar). */
  self_consumption_percent: number | null
  /** The report's real state: complete when every day of the period had readings. */
  days_with_data: number
  days_expected: number
}

export type ReportBill = {
  total_inr: number
  import_kwh: number
  export_kwh: number
  days: number
  tariff_verified: boolean
  tariff_is_fallback: boolean
  energy_charge_inr: number
  fixed_charge_inr: number
  export_credit_inr: number
  banked_units_in_kwh?: number
  banked_units_out_kwh?: number
}

export type ReportDetail = ReportSummary & {
  body: {
    narrative?: string
    insights?: { title?: string; text?: string }[]
    peak_day?: { date: string; kwh: number } | null
    best_solar_day?: { date: string; kwh: number } | null
    bill?: ReportBill | null
    [key: string]: unknown
  }
}

/** Reports belong to one home: `householdId` picks it, null/omitted = the caller's primary home. */
export const reportsApi = {
  list: (kind?: ReportSummary['kind'], householdId?: string | null) =>
    request<{ items: ReportSummary[]; count: number }>('/v2/assistant/reports', {
      query: { kind, limit: 24, household_id: householdId },
    }),
  detail: (id: string, householdId?: string | null) =>
    request<ReportDetail>(`/v2/assistant/reports/${id}`, { query: { household_id: householdId } }),
  /** The rendered page as text, to show in a sandboxed frame (never as a same-origin blob URL). */
  htmlText: async (id: string, householdId?: string | null) =>
    (await requestBlob(`/v2/assistant/reports/${id}/html`, { query: { household_id: householdId } })).text(),
}
