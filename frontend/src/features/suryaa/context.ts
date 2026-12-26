import type { LiveEnergy } from '@/api/endpoints/energy'
import {
  BATTERY_STATE_LABEL,
  GRID_STATE_LABEL,
  batteryFlow,
  formatKw,
  gridFlow,
  hasBattery,
  hasGrid,
  type SystemKind,
} from '@/features/energy/systemView'
import { isReported, percentOrDash } from '@/features/energy/reported'
import { estimatedFlags } from '@/features/energy/estimated'

/** Values the inverter does not report directly but the connector worked out from the others. */
const est = (text: string, estimated: boolean) => (estimated ? `${text} (estimated)` : text)

/** A home of unknown kind has a battery when the inverter reports one (stored energy or a level above zero). */
const reportsBattery = (battery: LiveEnergy['battery']) =>
  battery.status.toLowerCase() !== 'unavailable' &&
  ((isReported(battery.energy_available_kwh) && battery.energy_available_kwh > 0) ||
    (isReported(battery.soc_percent) && battery.soc_percent > 0))

/** `detail` is a second, smaller line (e.g. the battery's state under its charge). */
export type ContextRow = { label: string; value: string; detail?: string }

/**
 * The "Live context" card: what Suryaa is reading right now, in words. Parts the home does not have are left out
 * (no Grid row for an off-grid home, no Battery row without a battery); never a raw status enum or a signed number.
 */
export function liveContextRows(live: LiveEnergy | undefined, kind: SystemKind | null): ContextRow[] {
  if (!live) return []
  const estimated = estimatedFlags(live)
  const rows: ContextRow[] = [
    { label: 'Solar', value: est(formatKw(live.solar.power_kw), estimated.solarPower) },
  ]
  // Unknown kind: show the battery only when the inverter reports one.
  // A null level means the inverter does not report it: show a dash, never 0%.
  if (hasBattery(kind) || (kind === null && reportsBattery(live.battery))) {
    const flow = batteryFlow(live)
    const state =
      flow.state === 'idle'
        ? 'Idle'
        : est(`${BATTERY_STATE_LABEL[flow.state]} ${formatKw(flow.powerKw)}`, estimated.batteryPower)
    const soc = live.battery.soc_percent
    rows.push({
      label: 'Battery',
      value: percentOrDash(soc),
      detail: isReported(soc) ? state : `${state} · level not reported by your inverter`,
    })
  }
  rows.push({ label: 'Home load', value: est(formatKw(live.load.power_kw), estimated.homePower) })
  if (hasGrid(kind) || kind === null) {
    const flow = gridFlow(live, kind)
    if (flow.state !== 'not_connected') {
      const value =
        flow.state === 'importing' || flow.state === 'exporting'
          ? est(`${GRID_STATE_LABEL[flow.state]} ${formatKw(flow.powerKw)}`, estimated.gridPower)
          : GRID_STATE_LABEL[flow.state]
      rows.push({ label: 'Grid', value })
    }
  }
  return rows
}

export type SourceItem = { label: string; note?: string; available: boolean }

/**
 * The data Suryaa can actually check for this home. A weather forecast is not listed: it is off by default on the
 * server and the app cannot tell whether it is on. Documents are listed honestly ("none uploaded yet").
 */
export function availableSources(kind: SystemKind | null, documentCount: number | null): SourceItem[] {
  const sources: SourceItem[] = [
    { label: 'Inverter live data', available: true },
    { label: 'Home load history', available: true },
  ]
  if (hasBattery(kind)) sources.push({ label: 'Battery status and settings', available: true })
  if (hasGrid(kind)) sources.push({ label: 'Grid use and your tariff', available: true })
  if (documentCount !== null) {
    sources.push(
      documentCount > 0
        ? {
            label: 'Your documents',
            note: `${documentCount} uploaded`,
            available: true,
          }
        : { label: 'Your documents', note: 'none uploaded yet', available: false },
    )
  }
  return sources
}
