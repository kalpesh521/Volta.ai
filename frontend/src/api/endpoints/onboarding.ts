import { request } from '../http'

export const PANEL_TYPES = ['Monocrystalline', 'Polycrystalline', 'Thin-film', 'Bifacial'] as const
export const SYSTEM_TYPES = ['On-grid', 'Hybrid', 'Off-grid'] as const
export const INVERTER_BRANDS = ['Growatt', 'Fronius', 'SolarEdge', 'Huawei FusionSolar', 'Other'] as const
export const PRIMARY_GOALS = ['maximize_self_consumption', 'minimize_bill', 'preserve_backup'] as const
export const BACKUP_HOURS = [2, 4, 8] as const
export const METER_TYPES = ['Net metering', 'Gross metering', 'No export'] as const
export const TARIFF_TYPES = ['Flat rate', 'Time-of-use', 'Slab-based'] as const
export const APPLIANCE_KEYS = ['wash', 'heater', 'ev', 'pump', 'ac', 'fridge'] as const

export type PanelType = (typeof PANEL_TYPES)[number]
export type SystemType = (typeof SYSTEM_TYPES)[number]
export type InverterBrand = (typeof INVERTER_BRANDS)[number]
export type PrimaryGoal = (typeof PRIMARY_GOALS)[number]
export type MeterType = (typeof METER_TYPES)[number]
export type TariffType = (typeof TARIFF_TYPES)[number]
export type ApplianceKey = (typeof APPLIANCE_KEYS)[number]
export type OnboardingStep = 'system' | 'battery' | 'grid' | 'appliances'

export type SystemStepIn = {
  panel_type: PanelType
  panel_qty: number
  system_type: SystemType
  location?: string | null
  avg_monthly_bill?: number | null
  inverter_brand: InverterBrand
  inverter_capacity_kw: number
  primary_goal: PrimaryGoal
}
export type BatteryStepIn = {
  battery_capacity_kwh: number
  backup_hours: (typeof BACKUP_HOURS)[number]
  reserve_pct: number
}
export type GridStepIn = {
  meter_type: MeterType
  sanctioned_load_kw: number
  tariff_type: TariffType
  discom?: string | null
  energy_charge_inr_per_kwh?: number | null
  export_credit_inr_per_kwh?: number | null
}
export type ApplianceIn = { appliance_key: ApplianceKey; is_critical: boolean }

export type SolarSystem = SystemStepIn & {
  id: string
  household_id: string
  last_step: string
  is_complete: boolean
  is_primary: boolean
  completed_at: string | null
}
export type BatteryConfig = BatteryStepIn
export type GridConfig = GridStepIn & { energy_charge_inr_per_kwh: number; export_credit_inr_per_kwh: number }

export type OnboardingStatus = {
  is_complete: boolean
  last_step: string
  system_type: SystemType | null
  household_id: string | null
  is_primary: boolean
  steps_completed: OnboardingStep[]
  steps_required: OnboardingStep[]
  steps_remaining: OnboardingStep[]
  primary_goal: PrimaryGoal
}

export type OnboardingSummary = {
  system: SolarSystem
  battery: BatteryConfig | null
  grid: GridConfig | null
  appliances: ApplianceIn[]
  is_complete: boolean
  last_step: string
}

export type Home = {
  household_id: string
  is_primary: boolean
  is_complete: boolean
  system_type: SystemType
  location: string | null
  last_step: string
}
export type HomeList = { primary_household_id: string | null; homes: Home[] }

const scope = (householdId?: string) => (householdId ? { household_id: householdId } : undefined)

export const onboardingApi = {
  status: (householdId?: string) =>
    request<OnboardingStatus>('/onboarding/status', { query: scope(householdId) }),
  summary: (householdId?: string) =>
    request<OnboardingSummary>('/onboarding/summary', { query: scope(householdId) }),
  saveSystem: (body: SystemStepIn, householdId?: string) =>
    request<SolarSystem>('/onboarding/system', { method: 'PUT', body, query: scope(householdId) }),
  saveBattery: (body: BatteryStepIn, householdId?: string) =>
    request<SolarSystem>('/onboarding/battery', { method: 'PUT', body, query: scope(householdId) }),
  saveGrid: (body: GridStepIn, householdId?: string) =>
    request<SolarSystem>('/onboarding/grid', { method: 'PUT', body, query: scope(householdId) }),
  saveAppliances: (appliances: ApplianceIn[], householdId?: string) =>
    request<SolarSystem>('/onboarding/appliances', {
      method: 'PUT',
      body: { appliances },
      query: scope(householdId),
    }),
  complete: (householdId?: string) =>
    request<OnboardingStatus>('/onboarding/complete', { method: 'POST', query: scope(householdId) }),
  homes: () => request<HomeList>('/onboarding/homes'),
  /** Add another home. The backend creates it from the system step, so the body is that step's data. */
  createHome: (body: SystemStepIn) => request<SolarSystem>('/onboarding/homes', { method: 'POST', body }),
  /** Make a home the default for /energy/me/*; returns the refreshed home list. */
  setPrimaryHome: (householdId: string) =>
    request<HomeList>(`/onboarding/homes/${encodeURIComponent(householdId)}/primary`, { method: 'POST' }),
}
