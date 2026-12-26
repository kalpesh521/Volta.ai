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
  /** Local sunrise/sunset for the reading's day (Open-Meteo daily, else the simulator's solar-position calc). */
  sunrise?: string | null
  sunset?: string | null
  /** Sun above the horizon at the reading's timestamp. */
  is_day?: boolean | null
  /** "open-meteo" for the live forecast; "fallback" / "historical-style" for the modelled climate. */
  source?: string
  data_quality?: string
}

/** How a live value was obtained: read from the inverter, worked out from other values, or not reported at all. */
export type FieldQuality = 'measured' | 'derived' | 'missing'

/** "simulator" for demo data, else the connected inverter's provider ("solaredge", "fronius", "webhook", ...). */
export type DataSource = 'simulator' | 'solaredge' | 'fronius' | 'webhook' | (string & {})

export type LiveEnergy = {
  household_id: string
  timestamp: string
  data_source: DataSource
  /** "measured" / "partial" for a real inverter; the simulator sends its own values. */
  data_quality: string
  /**
   * Per-field quality keyed by backend TelemetryRecord field name (e.g. "home_load_power_kw"). Empty for simulator
   * data; older payloads omit it.
   */
  field_quality?: Record<string, FieldQuality>
  solar: { power_kw: number; energy_today_kwh: number; energy_total_kwh: number; energy_interval_kwh: number }
  load: {
    power_kw: number
    consumption_today_kwh: number
    consumption_total_kwh: number
    consumption_interval_kwh: number
  }
  battery: {
    /** null = not reported by the inverter. Never show or compute it as 0. */
    soc_percent: number | null
    /** null = not reported by the inverter. */
    soh_percent: number | null
    charge_power_kw: number
    discharge_power_kw: number
    /** Total stored energy; null = not reported by the inverter. */
    energy_available_kwh: number | null
    status: string
    temperature_c: number | null
    fault_code: string | null
  }
  grid: {
    status: string
    /** False while the grid cannot supply the home (outage-like status, or an off-grid home). Older payloads omit it. */
    available?: boolean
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
  location: {
    name: string | null
    label: string | null
    timezone: string | null
    latitude?: number | null
    longitude?: number | null
  } | null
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
  period_start?: string | null
  period_end?: string | null
  /** Highest 15-minute average home load of the day (maximum demand), kW. */
  peak_load_kw: number | null
  /** False when the home has never sent a reading (every total is zero). Older payloads omit it. */
  has_data?: boolean
  estimated_savings: number | null
  tariff_rate: number | null
  /** Why `estimated_savings` is null. */
  savings_unavailable_reason?: 'no_data' | 'off_grid' | 'no_tariff' | null
  /** Minutes of the local day the readings account for (sum of tick intervals). */
  covered_minutes?: number
  /** Minutes of the local day elapsed so far (1440 for past days, 0 for future days). */
  expected_minutes?: number
  coverage_ratio?: number | null
  /** Readings exist but cover less than 90% of the elapsed day (home created mid-day, ingest gap). */
  is_partial?: boolean
}

export type HourlyBucket = EnergyTotals & {
  hour_start: string
  reading_count: number
  /** Minutes of the hour the readings account for (sum of tick intervals). */
  covered_minutes?: number
  expected_minutes?: number
  coverage_ratio?: number | null
}
export type HourlySummary = {
  household_id: string
  date: string
  timezone: string
  /** False when the home has never sent a reading. */
  has_data?: boolean
  buckets: HourlyBucket[]
}

/** One daily summary per local day of [start, end], oldest first. */
export type DailyRange = {
  household_id: string
  timezone: string
  start: string
  end: string
  has_data: boolean
  days: DailySummary[]
}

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
  /** A "No export" meter: the inverter never sends power to the grid. */
  zero_export_mode?: boolean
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
  dailyRange: (from: string, to: string, householdId?: string) =>
    request<DailyRange>('/energy/me/daily-range', { query: scope(householdId, { from, to }) }),
  hourly: (date: string, householdId?: string) =>
    request<HourlySummary>('/energy/me/hourly', { query: scope(householdId, { date }) }),
  profile: (householdId?: string) =>
    request<EnergyProfile>('/energy/me/profile', { query: scope(householdId) }),
}
