import type { LiveEnergy } from '@/api/endpoints/energy'

/**
 * Grid statuses the backend treats as "no supply" (backend `domain/alerts.GRID_OUTAGE_STATES`). Used only when a live
 * payload predates the `grid.available` flag.
 */
export const GRID_OUTAGE_STATES = new Set(['outage', 'off', 'disconnected', 'islanded', 'down', 'offline', 'unavailable'])

/**
 * True while a grid-connected home has no grid supply. Prefers the backend's `grid.available` flag; an off-grid home
 * (status "off_grid") is never "down" — it has no grid to lose.
 */
export function isGridDown(live: Pick<LiveEnergy, 'grid'> | null | undefined): boolean {
  if (!live) return false
  const status = live.grid.status.trim().toLowerCase()
  if (status === 'off_grid') return false
  if (typeof live.grid.available === 'boolean') return !live.grid.available
  return GRID_OUTAGE_STATES.has(status)
}
