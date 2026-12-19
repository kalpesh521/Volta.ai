import type { EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { isReported } from './reported'

/**
 * One source of truth for how a home's energy is presented: which parts exist for its system type, which way power
 * flows, and the wording/rounding every screen uses. Overview and Live Flow both build on this so they never disagree
 * (e.g. "Discharging · 0.97 kW" on one screen and "-0.97 kW" on another).
 */

export type SystemKind = 'on_grid' | 'off_grid' | 'hybrid'

/** Below this, a flow is noise from sensor jitter and is shown as idle. */
export const FLOW_EPSILON_KW = 0.05

/** Onboarding stores 'On-grid' | 'Off-grid' | 'Hybrid'; the profile flags win when they disagree. */
export function systemKind(
  profile: Pick<EnergyProfile, 'system_type' | 'grid_available' | 'battery_present'> | null | undefined,
): SystemKind | null {
  if (!profile) return null
  if (profile.grid_available && profile.battery_present) return 'hybrid'
  if (profile.grid_available) return 'on_grid'
  if (profile.battery_present) return 'off_grid'
  const normalized = profile.system_type.toLowerCase().replace(/[^a-z]/g, '')
  if (normalized === 'offgrid') return 'off_grid'
  if (normalized === 'hybrid') return 'hybrid'
  return 'on_grid'
}

export const hasGrid = (kind: SystemKind | null) => kind === 'on_grid' || kind === 'hybrid'
export const hasBattery = (kind: SystemKind | null) => kind === 'off_grid' || kind === 'hybrid'

/** False for a "No export" meter: no export figures, chart series or credit lines are shown for it. */
export const exportsToGrid = (profile: Pick<EnergyProfile, 'zero_export_mode'> | null | undefined) =>
  !profile?.zero_export_mode

/** Grid states the backend treats as an outage (mirrors GRID_OUTAGE_STATES), for payloads without `grid.available`. */
const GRID_OUTAGE_STATES = new Set(['outage', 'off', 'disconnected', 'islanded'])
const GRID_OUTAGE_PATTERN = /down|offline|outage|unavailable/i

/**
 * True only for a grid-connected home whose grid cannot supply it right now. Off-grid homes ("off_grid") are never
 * "down". Uses the server's `grid.available` when present, else the status text.
 */
export function isGridDown(
  live: { grid: Pick<LiveEnergy['grid'], 'status' | 'available'> } | null | undefined,
): boolean {
  if (!live) return false
  const status = live.grid.status.trim().toLowerCase()
  if (status === 'off_grid') return false
  if (typeof live.grid.available === 'boolean') return !live.grid.available
  return GRID_OUTAGE_STATES.has(status) || GRID_OUTAGE_PATTERN.test(status)
}

export const SYSTEM_KIND_LABEL: Record<SystemKind, string> = {
  on_grid: 'On-grid',
  off_grid: 'Off-grid',
  hybrid: 'Hybrid',
}

export type BatteryFlow = { state: 'charging' | 'discharging' | 'idle'; powerKw: number }

/** Direction in words plus a positive magnitude; never a signed number in the UI. */
export function batteryFlow(live: LiveEnergy): BatteryFlow {
  const net = live.battery.charge_power_kw - live.battery.discharge_power_kw
  if (Math.abs(net) < FLOW_EPSILON_KW) return { state: 'idle', powerKw: 0 }
  return { state: net > 0 ? 'charging' : 'discharging', powerKw: Math.abs(net) }
}

export type GridFlow = {
  state: 'importing' | 'exporting' | 'idle' | 'outage' | 'not_connected'
  powerKw: number
}

export function gridFlow(live: LiveEnergy, kind: SystemKind | null): GridFlow {
  if (kind === 'off_grid' || live.grid.status === 'off_grid') return { state: 'not_connected', powerKw: 0 }
  if (isGridDown(live)) return { state: 'outage', powerKw: 0 }
  const net = live.grid.import_power_kw - live.grid.export_power_kw
  if (Math.abs(net) < FLOW_EPSILON_KW) return { state: 'idle', powerKw: 0 }
  return { state: net > 0 ? 'importing' : 'exporting', powerKw: Math.abs(net) }
}

export const BATTERY_STATE_LABEL: Record<BatteryFlow['state'], string> = {
  charging: 'Charging',
  discharging: 'Discharging',
  idle: 'Idle',
}

export const GRID_STATE_LABEL: Record<GridFlow['state'], string> = {
  importing: 'Importing',
  exporting: 'Exporting',
  idle: 'Idle',
  outage: 'Grid outage',
  not_connected: 'Not connected',
}

/** kW always with 2 decimals (instantaneous power); kWh with 1 decimal from 10 kWh up, else 2. */
export const formatKw = (kw: number) => `${kw.toFixed(2)} kW`
export const formatKwh = (kwh: number) => `${kwh.toFixed(Math.abs(kwh) >= 10 ? 1 : 2)} kWh`

/**
 * Energy stored in the battery right now (kWh): the inverter's figure, else state of charge × capacity, else null when
 * the inverter reports neither. Never a fake 0.
 */
export function storedKwh(
  battery: Pick<LiveEnergy['battery'], 'energy_available_kwh' | 'soc_percent'>,
  capacityKwh: number | null | undefined,
): number | null {
  if (isReported(battery.energy_available_kwh)) return battery.energy_available_kwh
  if (isReported(battery.soc_percent) && capacityKwh && capacityKwh > 0)
    return (battery.soc_percent * capacityKwh) / 100
  return null
}

/**
 * Hours the battery can carry the current load before it reaches the reserve.
 * `energy_available_kwh` is the TOTAL stored energy (state of charge × capacity), so the reserve must be subtracted.
 * Returns null when the inputs needed for an honest answer are missing.
 */
export function backupHoursAboveReserve(
  live: LiveEnergy | undefined,
  profile:
    | Pick<EnergyProfile, 'battery_present' | 'battery_capacity_kwh' | 'battery_minimum_soc_percent'>
    | null
    | undefined,
  minLoadKw = 0.1,
): number | null {
  if (!live || !profile?.battery_present || profile.battery_capacity_kwh <= 0) return null
  const stored = storedKwh(live.battery, profile.battery_capacity_kwh)
  if (stored === null) return null
  const reserveKwh = (profile.battery_capacity_kwh * profile.battery_minimum_soc_percent) / 100
  const usableKwh = Math.max(0, stored - reserveKwh)
  return usableKwh / Math.max(minLoadKw, live.load.power_kw)
}

/** Hours until the battery is full at the current net charging power, or null when it is not charging. */
export function hoursToFull(
  live: LiveEnergy | undefined,
  profile: Pick<EnergyProfile, 'battery_capacity_kwh'> | null | undefined,
): number | null {
  if (!live || !profile || profile.battery_capacity_kwh <= 0) return null
  const flow = batteryFlow(live)
  if (flow.state !== 'charging') return null
  const stored = storedKwh(live.battery, profile.battery_capacity_kwh)
  if (stored === null) return null
  const missingKwh = Math.max(0, profile.battery_capacity_kwh - stored)
  return missingKwh / flow.powerKw
}

/** "6 h 40 m", "45 m", or "—". Minutes never round up to 60. */
export function formatDuration(hours: number | null): string {
  if (hours === null || !Number.isFinite(hours)) return '—'
  const totalMinutes = Math.max(0, Math.round(hours * 60))
  const h = Math.floor(totalMinutes / 60)
  const m = totalMinutes % 60
  return h > 0 ? `${h} h ${String(m).padStart(2, '0')} m` : `${m} m`
}

/** Local clock time `hours` from `now`, e.g. "05:40" — for "Battery lasts until 05:40". */
export function clockAfter(hours: number, now: Date = new Date(), timeZone?: string): string {
  const at = new Date(now.getTime() + hours * 3_600_000)
  return at.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone })
}
