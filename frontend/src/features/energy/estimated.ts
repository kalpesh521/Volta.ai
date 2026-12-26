import type { LiveEnergy } from '@/api/endpoints/energy'
import { isDemoSource } from '@/features/energy/reported'

/**
 * A real inverter does not report every value. The connector works the missing one out from the others
 * (solar + import + discharge = load + export + charge) and tags it "derived" in `field_quality`, keyed by the
 * backend TelemetryRecord field name (docs/inverter-connectors.md §3). Screens mark those values as estimated.
 * Simulator data carries no field_quality and is never marked.
 */
export const ESTIMATED_LABEL = 'est.'
export const ESTIMATED_TEXT = "Estimated from your other readings: your inverter doesn't report this directly"
export const FLOWS_ESTIMATED_TEXT = "Flows are calculated from your inverter's totals"

type QualityInput = Pick<LiveEnergy, 'data_source' | 'field_quality'> & {
  battery?: Pick<LiveEnergy['battery'], 'status'>
}

/** Live data from a connected inverter that says how each value was obtained. */
export const hasFieldQuality = (live: QualityInput | null | undefined): live is QualityInput =>
  !!live && !isDemoSource(live.data_source) && Object.keys(live.field_quality ?? {}).length > 0

/**
 * The normalizer does not tag "today" totals. Each comes from the lifetime counter when the inverter has one (then it
 * is measured), else from the power reading over time, so it is estimated exactly when that power is.
 */
const TODAY_SOURCES: Record<string, { total: string | null; power: string }> = {
  solar_energy_today_kwh: { total: 'solar_energy_total_kwh', power: 'solar_power_kw' },
  home_consumption_today_kwh: { total: 'home_consumption_total_kwh', power: 'home_load_power_kw' },
  grid_import_today_kwh: { total: 'total_import_kwh', power: 'grid_import_power_kw' },
  grid_export_today_kwh: { total: 'total_export_kwh', power: 'grid_export_power_kw' },
  battery_charge_today_kwh: { total: null, power: 'battery_charge_power_kw' },
  battery_discharge_today_kwh: { total: null, power: 'battery_discharge_power_kw' },
}

/** True when the backend worked this field out from other readings instead of reading it from the inverter. */
export function isEstimated(live: QualityInput | null | undefined, field: string): boolean {
  if (!hasFieldQuality(live)) return false
  // A home without a battery gets zeros tagged "derived": there is nothing to estimate.
  if (field.startsWith('battery_') && live.battery?.status?.toLowerCase() === 'unavailable') return false
  const quality = live.field_quality!
  if (quality[field]) return quality[field] === 'derived'
  const today = TODAY_SOURCES[field]
  if (!today) return false
  if (today.total && quality[today.total] === 'measured') return false
  return quality[today.power] === 'derived'
}

/** Every energy flow between parts: always worked out from the totals for a connected inverter. */
export const FLOW_FIELDS = [
  'solar_to_home_kw',
  'solar_to_battery_kw',
  'solar_to_grid_kw',
  'battery_to_home_kw',
  'grid_to_home_kw',
  'grid_to_battery_kw',
] as const

export const flowsEstimated = (live: QualityInput | null | undefined) =>
  FLOW_FIELDS.some((field) => isEstimated(live, field))

/** The values screens show, each with the backend field it comes from. The one place that maps the two. */
export type EstimatedFlags = {
  solarPower: boolean
  homePower: boolean
  /** The battery's charge or discharge power, whichever is active. */
  batteryPower: boolean
  /** The grid's import or export power, whichever is active. */
  gridPower: boolean
  batteryLevel: boolean
  batteryStored: boolean
  solarToday: boolean
  homeToday: boolean
  gridImportToday: boolean
  gridExportToday: boolean
  batteryChargedToday: boolean
  batteryUsedToday: boolean
  flows: boolean
}

export const NO_ESTIMATES: EstimatedFlags = {
  solarPower: false,
  homePower: false,
  batteryPower: false,
  gridPower: false,
  batteryLevel: false,
  batteryStored: false,
  solarToday: false,
  homeToday: false,
  gridImportToday: false,
  gridExportToday: false,
  batteryChargedToday: false,
  batteryUsedToday: false,
  flows: false,
}

type FlagsInput = QualityInput & {
  battery: Pick<LiveEnergy['battery'], 'status' | 'charge_power_kw' | 'discharge_power_kw'>
  grid: Pick<LiveEnergy['grid'], 'import_power_kw' | 'export_power_kw'>
}

/** Which displayed values are estimated. Also a `useLiveEnergy` selector: plain booleans, so it re-renders rarely. */
export function estimatedFlags(live: FlagsInput | null | undefined): EstimatedFlags {
  if (!live || !hasFieldQuality(live)) return NO_ESTIMATES
  const is = (field: string) => isEstimated(live, field)
  const charging = live.battery.charge_power_kw >= live.battery.discharge_power_kw
  const importing = live.grid.import_power_kw >= live.grid.export_power_kw
  return {
    solarPower: is('solar_power_kw'),
    homePower: is('home_load_power_kw'),
    batteryPower: is(charging ? 'battery_charge_power_kw' : 'battery_discharge_power_kw'),
    gridPower: is(importing ? 'grid_import_power_kw' : 'grid_export_power_kw'),
    batteryLevel: is('battery_soc_percent'),
    batteryStored: is('battery_energy_available_kwh'),
    solarToday: is('solar_energy_today_kwh'),
    homeToday: is('home_consumption_today_kwh'),
    gridImportToday: is('grid_import_today_kwh'),
    gridExportToday: is('grid_export_today_kwh'),
    batteryChargedToday: is('battery_charge_today_kwh'),
    batteryUsedToday: is('battery_discharge_today_kwh'),
    flows: flowsEstimated(live),
  }
}
