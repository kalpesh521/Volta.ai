import { request } from '../http'

export type ForecastPoint = { hour: string; start: string; low: number; likely: number; high: number }
export type BatteryPoint = { hour: string; at: string; soc: number }
export type BatteryPlan = { reserve_percent: number; capacity_kwh: number; points: BatteryPoint[] }
export type BestTime = {
  appliance: string
  window: string
  usual_start: string
  /** For ONE run at this time instead of the usual start; 0 = already the cheapest, null = not priced. */
  saving_inr: number | null
  unverified: boolean
  basis: string
}
export type SectionStatus = 'ok' | 'unavailable' | 'not_in_plan' | 'not_applicable'

export type Forecast = {
  household_id: string
  generated_at: string
  timezone: string | null
  hours: number
  forecast_status: 'ok' | 'unavailable'
  forecast_note: string | null
  points: ForecastPoint[]
  /** Exactly the sum of `points[].likely` (one hour each). */
  expected_kwh: number | null
  expected_kwh_low: number | null
  expected_kwh_high: number | null
  confidence: 'high' | 'medium' | 'low' | null
  plan_status: SectionStatus
  plan_note: string | null
  battery_plan: BatteryPlan | null
  best_times: BestTime[]
}

export const insightsApi = {
  forecast: (householdId?: string | null, hours = 24) =>
    request<Forecast>('/energy/me/forecast', { query: { household_id: householdId, hours } }),
}
