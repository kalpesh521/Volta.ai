import { z } from 'zod'
import {
  APPLIANCE_KEYS,
  INVERTER_BRANDS,
  METER_TYPES,
  PANEL_TYPES,
  PRIMARY_GOALS,
  SYSTEM_TYPES,
  TARIFF_TYPES,
  type ApplianceKey,
} from '@/api/endpoints/onboarding'
import type { WizardStep } from './steps'

const num = (message: string, min = 1) => z.number({ error: message }).min(min, message)

export const wizardSchema = z.object({
  panel_type: z.enum(PANEL_TYPES),
  panel_qty: num('Enter how many panels you have').int('Use a whole number'),
  system_type: z.enum(SYSTEM_TYPES),
  location: z.string().trim().max(200).optional(),
  avg_monthly_bill: z
    .number()
    .min(0)
    .optional()
    .or(z.nan().transform(() => undefined)),
  inverter_brand: z.enum(INVERTER_BRANDS),
  inverter_capacity_kw: num('Enter your system capacity in kW'),
  primary_goal: z.enum(PRIMARY_GOALS),
  battery_capacity_kwh: num('Enter battery capacity in kWh'),
  backup_hours: z.union([z.literal(2), z.literal(4), z.literal(8)]),
  reserve_pct: z.number().min(5).max(50),
  meter_type: z.enum(METER_TYPES),
  // Same range as the API and the grid_configs table (1–100 kW).
  sanctioned_load_kw: z
    .number({ error: 'Enter your sanctioned load in kW (it is printed on your electricity bill)' })
    .min(1, 'Sanctioned load must be at least 1 kW')
    .max(100, 'Sanctioned load can be at most 100 kW for a home connection'),
  tariff_type: z.enum(TARIFF_TYPES),
  discom: z.string().trim().max(100).optional(),
  appliances: z.array(z.object({ appliance_key: z.enum(APPLIANCE_KEYS), is_critical: z.boolean() })),
})

export type WizardValues = z.infer<typeof wizardSchema>

export const STEP_FIELDS: Record<WizardStep, (keyof WizardValues)[]> = {
  panels: ['panel_type', 'panel_qty', 'system_type', 'location', 'avg_monthly_bill'],
  inverter: ['inverter_brand', 'inverter_capacity_kw', 'primary_goal'],
  battery: ['battery_capacity_kwh', 'backup_hours', 'reserve_pct'],
  grid: ['meter_type', 'sanctioned_load_kw', 'tariff_type', 'discom'],
  appliances: ['appliances'],
  review: [],
}

export const APPLIANCE_LABELS: Record<ApplianceKey, string> = {
  wash: 'Washing machine',
  heater: 'Water heater / geyser',
  ev: 'EV charger',
  pump: 'Water pump',
  ac: 'Air conditioner',
  fridge: 'Refrigerator',
}

export const GOAL_LABELS: Record<WizardValues['primary_goal'], { title: string; body: string }> = {
  maximize_self_consumption: { title: 'Use more of my sun', body: 'Run on solar as much as possible.' },
  minimize_bill: { title: 'Lowest bill', body: 'Optimise for the smallest monthly bill.' },
  preserve_backup: { title: 'Backup first', body: 'Keep the battery ready for outages.' },
}

export const WIZARD_DEFAULTS: WizardValues = {
  panel_type: 'Monocrystalline',
  panel_qty: 12,
  system_type: 'Hybrid',
  location: '',
  avg_monthly_bill: undefined,
  inverter_brand: 'Growatt',
  inverter_capacity_kw: 5,
  primary_goal: 'maximize_self_consumption',
  battery_capacity_kwh: 10,
  backup_hours: 4,
  reserve_pct: 20,
  meter_type: 'Net metering',
  sanctioned_load_kw: 5,
  tariff_type: 'Flat rate',
  discom: '',
  appliances: [
    { appliance_key: 'wash', is_critical: false },
    { appliance_key: 'heater', is_critical: false },
    { appliance_key: 'fridge', is_critical: true },
  ],
}
