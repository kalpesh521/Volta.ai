import type { DailySummary } from '@/api/endpoints/energy'
import { ENERGY_EPSILON_KWH } from './overviewView'
import type { SystemKind } from './systemView'

// Backup time lives in systemView.ts (`backupHoursAboveReserve` + `formatDuration`): it needs the profile's battery
// capacity to subtract the reserve from the TOTAL stored energy, so there is deliberately no second helper here.

export { isGridDown } from './systemView'

/**
 * Share of today's home use not drawn from the grid (solar directly or via the battery), 0–100, or null when it
 * cannot be stated honestly: no readings yet, almost no consumption, or an off-grid home (always 100% by
 * construction, so meaningless). Pass the home's `kind` (from `systemKind(profile)`) whenever it is known; callers
 * that omit it must hide the figure for off-grid homes themselves. The one self-sufficiency helper for every screen.
 */
export function selfPowered(daily: DailySummary | null | undefined, kind?: SystemKind | null) {
  if (kind === 'off_grid') return null
  if (!daily || daily.reading_count <= 0 || daily.home_consumption_kwh < ENERGY_EPSILON_KWH) return null
  const share = 1 - Math.max(0, daily.grid_import_kwh) / daily.home_consumption_kwh
  return Math.max(0, Math.min(100, share * 100))
}
