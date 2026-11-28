import type { DailySummary, LiveEnergy } from '@/api/endpoints/energy'

export const batteryNet = (live: LiveEnergy) => live.battery.charge_power_kw - live.battery.discharge_power_kw

export const gridNet = (live: LiveEnergy) => live.grid.import_power_kw - live.grid.export_power_kw

export const isGridDown = (live: LiveEnergy | undefined) =>
  !!live && /down|offline|outage|unavailable/i.test(live.grid.status)

export function selfPowered(daily: DailySummary | null | undefined) {
  if (!daily || daily.home_consumption_kwh <= 0) return null
  return Math.max(0, Math.min(100, (1 - daily.grid_import_kwh / daily.home_consumption_kwh) * 100))
}

export function backupHours(live: LiveEnergy | undefined, reservePct = 20, capacityKwh?: number) {
  if (!live) return null
  const load = Math.max(0.3, live.load.power_kw)
  const reserveKwh = capacityKwh ? (capacityKwh * reservePct) / 100 : 0
  return Math.max(0, (live.battery.energy_available_kwh - reserveKwh) / load)
}

export function formatHours(hours: number | null) {
  if (hours === null || !Number.isFinite(hours)) return '—'
  const h = Math.floor(hours)
  const m = Math.round((hours - h) * 60)
  return `${h} h ${String(m).padStart(2, '0')} m`
}
