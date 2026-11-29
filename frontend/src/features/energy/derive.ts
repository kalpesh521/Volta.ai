import type { DailySummary, LiveEnergy } from '@/api/endpoints/energy'
import type { SystemKind } from './systemView'

// Backup time lives in systemView.ts (`backupHoursAboveReserve` + `formatDuration`): it needs the profile's battery
// capacity to subtract the reserve from the TOTAL stored energy, so there is deliberately no second helper here.

export const batteryNet = (live: LiveEnergy) => live.battery.charge_power_kw - live.battery.discharge_power_kw

export const gridNet = (live: LiveEnergy) => live.grid.import_power_kw - live.grid.export_power_kw

/** True only for a grid-connected home whose grid is reported down. Off-grid homes ("off_grid") are never "down". */
export const isGridDown = (live: LiveEnergy | undefined) =>
  !!live && live.grid.status !== 'off_grid' && /down|offline|outage|unavailable/i.test(live.grid.status)

/**
 * Share of today's home use not drawn from the grid, 0–100, or null when it cannot be stated honestly:
 * no readings yet, no consumption, or an off-grid home (always 100% by construction, so meaningless).
 * Pass the home's `kind` (from `systemKind(profile)`) whenever it is known; callers that omit it must hide the
 * figure for off-grid homes themselves.
 */
export function selfPowered(daily: DailySummary | null | undefined, kind?: SystemKind | null) {
  if (kind === 'off_grid') return null
  if (!daily || daily.reading_count === 0 || daily.home_consumption_kwh <= 0) return null
  return Math.max(0, Math.min(100, (1 - daily.grid_import_kwh / daily.home_consumption_kwh) * 100))
}
