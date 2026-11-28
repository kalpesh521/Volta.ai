import { request } from '../http'

export type DeviceReading = {
  device_id: string
  device_name: string
  device_type: string
  rated_power_kw: number
  current_state: string
  current_power_kw: number
  energy_interval_kwh: number
  critical: boolean
  controllable: boolean
  device_priority: number
}

export type WeatherRecord = {
  timestamp: string
  temperature_c: number
  humidity_percent: number
  cloud_cover_percent: number
  precipitation_probability_percent: number
  shortwave_radiation_wm2: number
  weather_code: number | null
}

export type LiveEnergy = {
  household_id: string
  timestamp: string
  data_source: string
  data_quality: string
  solar: { power_kw: number; energy_today_kwh: number; energy_total_kwh: number; energy_interval_kwh: number }
  load: {
    power_kw: number
    consumption_today_kwh: number
    consumption_total_kwh: number
    consumption_interval_kwh: number
  }
  battery: {
    soc_percent: number
    soh_percent: number
    charge_power_kw: number
    discharge_power_kw: number
    energy_available_kwh: number
    status: string
    temperature_c: number | null
    fault_code: string | null
  }
  grid: {
    status: string
    import_power_kw: number
    export_power_kw: number
    total_import_kwh: number
    total_export_kwh: number
    voltage_v: number | null
    frequency_hz: number | null
  }
  flows: {
    solar_to_home_kw: number
    solar_to_battery_kw: number
    solar_to_grid_kw: number
    battery_to_home_kw: number
    grid_to_home_kw: number
    grid_to_battery_kw?: number
    unserved_load_kw: number
    solar_curtailed_kw?: number
  }
  devices: DeviceReading[]
  weather: WeatherRecord | null
  location: { name: string | null; label: string | null; timezone: string | null } | null
  energy_balance_status: string
  energy_balance_error_kw: number
  energy_balance_valid: boolean
  scenario: string | null
  warnings: string[]
}

export type EnergyTotals = {
  solar_generation_kwh: number
  home_consumption_kwh: number
  grid_import_kwh: number
  grid_export_kwh: number
  battery_charge_kwh: number
  battery_discharge_kwh: number
}

export type DailySummary = EnergyTotals & {
  household_id: string
  date: string
  timezone: string
  reading_count: number
  peak_load_kw: number | null
  estimated_savings: number | null
  tariff_rate: number | null
}

export type HourlyBucket = EnergyTotals & { hour_start: string; reading_count: number }
export type HourlySummary = { household_id: string; date: string; timezone: string; buckets: HourlyBucket[] }

export type EnergyProfile = {
  household_id: string
  system_type: string
  panel_type: string
  panel_qty: number
  solar_capacity_kwp: number
  inverter_capacity_kw: number
  battery_present: boolean
  battery_capacity_kwh: number
  battery_minimum_soc_percent: number
  grid_available: boolean
  location: string | null
  tariff_type: string | null
  tariff_rate: number | null
  export_credit_inr_per_kwh: number | null
  meter_type: string | null
  devices: {
    device_id: string
    device_name: string
    device_type: string
    rated_power_kw: number
    critical: boolean
    controllable: boolean
  }[]
}

const scope = (householdId?: string, extra: Record<string, string> = {}) => ({
  ...(householdId ? { household_id: householdId } : {}),
  ...extra,
})

export const energyApi = {
  live: (householdId?: string) => request<LiveEnergy>('/energy/me/live', { query: scope(householdId) }),
  daily: (date: string, householdId?: string) =>
    request<DailySummary>('/energy/me/daily', { query: scope(householdId, { date }) }),
  hourly: (date: string, householdId?: string) =>
    request<HourlySummary>('/energy/me/hourly', { query: scope(householdId, { date }) }),
  profile: (householdId?: string) =>
    request<EnergyProfile>('/energy/me/profile', { query: scope(householdId) }),
}
