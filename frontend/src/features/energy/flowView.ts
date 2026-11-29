import type { EnergyProfile, HourlyBucket, HourlySummary, LiveEnergy } from '@/api/endpoints/energy'
import { LIVE_MAX_AGE_MS } from './freshness'
import {
  FLOW_EPSILON_KW,
  batteryFlow,
  gridFlow,
  hasBattery,
  hasGrid,
  type BatteryFlow,
  type GridFlow,
  type SystemKind,
} from './systemView'

/**
 * Pure presentation rules for the Live Flow screen, built on systemView so Live Flow and Overview never disagree.
 * Everything here is unit tested in flowView.test.ts.
 */

// ---------------------------------------------------------------------------------------------------------------------
// Today's power curve (hourly buckets → per-hour average kW)
// ---------------------------------------------------------------------------------------------------------------------

/** The hourly API also returns coverage per bucket; older responses may omit it, so every field is optional. */
export type HourlyBucketWithCoverage = HourlyBucket & {
  covered_minutes?: number
  expected_minutes?: number
  coverage_ratio?: number | null
}

export type CurveKey = 'solar' | 'home' | 'batteryCharge' | 'batteryDischarge' | 'gridImport' | 'gridExport'
export type CurveValues = Record<CurveKey, number>

/**
 * - measured: the hour has readings for (almost) all of its elapsed minutes
 * - partial: readings cover less than PARTIAL_HOUR_COVERAGE of the elapsed minutes, or the hour is still running
 * - gap: the hour has passed (or started) but holds no readings — drawn as a break in the lines, never as zero
 * - future: the hour has not started yet
 */
export type HourStatus = 'measured' | 'partial' | 'gap' | 'future'

export type CurvePoint = {
  index: number
  /** Local clock label of the hour start in the home's zone, e.g. "13:00". */
  label: string
  status: HourStatus
  inProgress: boolean
  /** Share of the elapsed minutes that hold a reading (0–1), null when unknown or nothing elapsed. */
  coverage: number | null
  /** Average power over the measured minutes of the hour; null for gaps and future hours. */
  kw: CurveValues | null
  /** Energy actually recorded in the hour. */
  kwh: CurveValues
}

/** Same threshold the backend uses for a partial day. */
export const PARTIAL_HOUR_COVERAGE = 0.9

const zero: CurveValues = {
  solar: 0,
  home: 0,
  batteryCharge: 0,
  batteryDischarge: 0,
  gridImport: 0,
  gridExport: 0,
}

const bucketKwh = (b: HourlyBucket): CurveValues => ({
  solar: b.solar_generation_kwh,
  home: b.home_consumption_kwh,
  batteryCharge: b.battery_charge_kwh,
  batteryDischarge: b.battery_discharge_kwh,
  gridImport: b.grid_import_kwh,
  gridExport: b.grid_export_kwh,
})

export function hourLabel(iso: string, timeZone: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone })
}

/**
 * One point per bucket of the home's local day (23/24/25 on DST days — we follow the API, never assume 24).
 *
 * A full hour's kWh equals its average kW. For an hour that is still running or has missing readings the recorded
 * kWh only covers part of the hour, so dividing by 1 h would show a false dip; instead we divide by the minutes that
 * actually hold readings (the backend ticks once a minute and `covered_minutes` counts distinct minutes with a tick).
 */
export function buildPowerCurve(
  hourly: Pick<HourlySummary, 'timezone' | 'buckets'> | null | undefined,
  now: Date = new Date(),
): CurvePoint[] {
  if (!hourly) return []
  const timeZone = hourly.timezone
  return (hourly.buckets as HourlyBucketWithCoverage[]).map((bucket, index) => {
    const kwh = bucketKwh(bucket)
    const start = new Date(bucket.hour_start).getTime()
    const started = Number.isNaN(start) ? true : start <= now.getTime()
    const elapsed =
      bucket.expected_minutes ??
      (started ? Math.min(60, Math.max(0, Math.floor((now.getTime() - start) / 60_000))) : 0)
    const inProgress = started && elapsed < 60
    const covered = bucket.covered_minutes
    const coverage =
      bucket.coverage_ratio ?? (covered !== undefined && elapsed > 0 ? Math.min(1, covered / elapsed) : null)
    const label = hourLabel(bucket.hour_start, timeZone)

    if (bucket.reading_count <= 0) {
      return {
        index,
        label,
        status: started ? 'gap' : 'future',
        inProgress,
        coverage,
        kw: null,
        kwh: { ...zero },
      }
    }
    const measuredMinutes = covered !== undefined && covered > 0 ? Math.min(60, covered) : 60
    const factor = 60 / measuredMinutes
    const kw = Object.fromEntries(
      Object.entries(kwh).map(([key, value]) => [key, value * factor]),
    ) as CurveValues
    const partial = inProgress || (coverage !== null && coverage < PARTIAL_HOUR_COVERAGE)
    return { index, label, status: partial ? 'partial' : 'measured', inProgress, coverage, kw, kwh }
  })
}

/** Split a series into runs of consecutive hours with data, so gaps break the line instead of dropping to zero. */
export function curveSegments(
  points: readonly CurvePoint[],
  key: CurveKey,
): { index: number; kw: number }[][] {
  const segments: { index: number; kw: number }[][] = []
  let current: { index: number; kw: number }[] = []
  for (const point of points) {
    if (point.kw) current.push({ index: point.index, kw: point.kw[key] })
    else if (current.length) {
      segments.push(current)
      current = []
    }
  }
  if (current.length) segments.push(current)
  return segments
}

/** The hour with the highest average solar power today, or null when nothing was generated. */
export function peakHour(
  points: readonly CurvePoint[],
  key: CurveKey = 'solar',
): { label: string; endLabel: string | null; kw: number; partial: boolean } | null {
  let best: CurvePoint | null = null
  for (const point of points) {
    if (!point.kw || point.kw[key] < FLOW_EPSILON_KW) continue
    if (!best || point.kw[key] > best.kw![key]) best = point
  }
  if (!best) return null
  const next = points[best.index + 1]
  return {
    label: best.label,
    endLabel: next?.label ?? null,
    kw: best.kw![key],
    partial: best.status === 'partial',
  }
}

/** Latest hour that holds readings — the default hour the chart readout shows. */
export function latestMeasuredIndex(points: readonly CurvePoint[]): number | null {
  for (let i = points.length - 1; i >= 0; i -= 1) if (points[i]!.kw) return i
  return null
}

/**
 * Today's energy totals from the hourly buckets.
 * The live `grid.total_import_kwh` / `total_export_kwh` are lifetime meter counters, not today's figures, so the sum
 * of today's hourly buckets is the accurate source for grid import/export. We use the same sums for solar and home so
 * every "today" number on the screen comes from the same interval data the chart and the daily summary use.
 */
export function todayTotals(
  hourly: Pick<HourlySummary, 'buckets'> | null | undefined,
): (CurveValues & { readingCount: number }) | null {
  if (!hourly) return null
  const totals = { ...zero, readingCount: 0 }
  for (const bucket of hourly.buckets) {
    const kwh = bucketKwh(bucket)
    for (const key of Object.keys(zero) as CurveKey[]) totals[key] += kwh[key]
    totals.readingCount += bucket.reading_count
  }
  return totals
}

/** Nice axis maximum and ticks for a kW axis. */
export function niceAxis(maxValue: number, tickCount = 4): { max: number; ticks: number[] } {
  const raw = Math.max(maxValue, 0.1) / tickCount
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * magnitude >= raw) ?? 10) * magnitude
  const max = step * Math.ceil(Math.max(maxValue, 0.1) / step)
  const ticks: number[] = []
  for (let v = 0; v <= max + step / 1000; v += step) ticks.push(Number(v.toFixed(6)))
  return { max, ticks }
}

// ---------------------------------------------------------------------------------------------------------------------
// Live network (hub model) and power balance
// ---------------------------------------------------------------------------------------------------------------------

export type NetworkModel = {
  kind: SystemKind | null
  solarKw: number
  homeKw: number
  battery: BatteryFlow | null
  grid: GridFlow | null
  /** Off-grid home whose demand the system could not cover right now. */
  unservedKw: number
}

/**
 * Every node exchanges power with the inverter/bus in the middle: solar always flows in, the home always draws, the
 * battery and grid can go either way. Using the systemView flows keeps directions and magnitudes identical to Overview.
 * Parts the system type does not have are null (hidden), never shown as "0.00 kW idle".
 */
export function networkModel(live: LiveEnergy, kind: SystemKind | null): NetworkModel {
  const solarKw = live.solar.power_kw >= FLOW_EPSILON_KW ? live.solar.power_kw : 0
  const homeKw = live.load.power_kw >= FLOW_EPSILON_KW ? live.load.power_kw : 0
  const unserved = live.flows?.unserved_load_kw ?? 0
  return {
    kind,
    solarKw,
    homeKw,
    // A null kind means the profile is still loading: show what the reading says rather than hiding parts.
    battery: kind === null || hasBattery(kind) ? batteryFlow(live) : null,
    grid: kind === null || hasGrid(kind) ? gridFlow(live, kind) : null,
    unservedKw: unserved >= FLOW_EPSILON_KW ? unserved : 0,
  }
}

const kw2 = (kw: number) => `${kw.toFixed(2)} kW`

/** Plain-language list of what is flowing right now — the diagram's text alternative. */
export type NetworkPart = 'solar' | 'home' | 'battery' | 'grid' | 'unserved'

export function describeNetworkParts(model: NetworkModel): { part: NetworkPart; text: string }[] {
  const lines: { part: NetworkPart; text: string }[] = []
  lines.push({
    part: 'solar',
    text: model.solarKw > 0 ? `Solar is producing ${kw2(model.solarKw)}.` : 'Solar is not producing.',
  })
  lines.push({
    part: 'home',
    text:
      model.homeKw > 0 ? `Your home is using ${kw2(model.homeKw)}.` : 'Your home is using almost nothing.',
  })
  if (model.battery) {
    lines.push({
      part: 'battery',
      text:
        model.battery.state === 'idle'
          ? 'The battery is idle.'
          : `The battery is ${model.battery.state} at ${kw2(model.battery.powerKw)}.`,
    })
  }
  if (model.grid) {
    const g = model.grid
    const text =
      g.state === 'not_connected'
        ? 'No grid connection.'
        : g.state === 'outage'
          ? 'The grid is down (outage).'
          : g.state === 'idle'
            ? 'Nothing is flowing to or from the grid.'
            : g.state === 'importing'
              ? `Importing ${kw2(g.powerKw)} from the grid.`
              : `Exporting ${kw2(g.powerKw)} to the grid.`
    lines.push({ part: 'grid', text })
  }
  if (model.unservedKw > 0)
    lines.push({ part: 'unserved', text: `${kw2(model.unservedKw)} of demand is not being met.` })
  return lines
}

export function describeNetwork(model: NetworkModel): string[] {
  return describeNetworkParts(model).map((line) => line.text)
}

export type BalanceRow = { label: string; kw: number }
export type PowerBalance = {
  sources: BalanceRow[]
  uses: BalanceRow[]
  sourcesKw: number
  usesKw: number
  /** sources − uses; positive means more came in than we can account for going out. */
  differenceKw: number
  balanced: boolean
}

/** Rounding and sensor timing make tiny mismatches normal; beyond this we say so. */
export function balanceTolerance(usesKw: number) {
  return Math.max(0.1, usesKw * 0.03)
}

/** Energy in = energy out, using the same net battery/grid flows as the diagram; grid terms only for grid homes. */
export function powerBalance(live: LiveEnergy, kind: SystemKind | null): PowerBalance {
  const model = networkModel(live, kind)
  const sources: BalanceRow[] = [{ label: 'Solar', kw: model.solarKw }]
  const uses: BalanceRow[] = [{ label: 'Home', kw: model.homeKw }]
  if (model.battery) {
    sources.push({
      label: 'Battery discharge',
      kw: model.battery.state === 'discharging' ? model.battery.powerKw : 0,
    })
    uses.push({
      label: 'Battery charging',
      kw: model.battery.state === 'charging' ? model.battery.powerKw : 0,
    })
  }
  if (model.grid && model.grid.state !== 'not_connected') {
    sources.push({ label: 'Grid import', kw: model.grid.state === 'importing' ? model.grid.powerKw : 0 })
    uses.push({ label: 'Grid export', kw: model.grid.state === 'exporting' ? model.grid.powerKw : 0 })
  }
  const sourcesKw = sources.reduce((sum, row) => sum + row.kw, 0)
  const usesKw = uses.reduce((sum, row) => sum + row.kw, 0)
  const differenceKw = sourcesKw - usesKw
  return {
    sources,
    uses,
    sourcesKw,
    usesKw,
    differenceKw,
    balanced: Math.abs(differenceKw) <= balanceTolerance(usesKw),
  }
}

/** Line thickness for a flow: thin at a trickle, thick near the system's rated power. */
export function flowStrokeWidth(kw: number, ratedKw: number, min = 1.5, max = 6): number {
  if (kw < FLOW_EPSILON_KW) return min
  const ratio = Math.min(1, kw / Math.max(1, ratedKw))
  return Number((min + (max - min) * Math.sqrt(ratio)).toFixed(2))
}

/** Seconds per dash cycle: faster for more power, within a calm range. */
export function flowDurationS(kw: number, ratedKw: number): number {
  const ratio = Math.min(1, kw / Math.max(1, ratedKw))
  return Number((2.4 - 1.5 * ratio).toFixed(2))
}

// ---------------------------------------------------------------------------------------------------------------------
// Detail cards
// ---------------------------------------------------------------------------------------------------------------------

/** Current solar output as a share of the array's nameplate kWp (DC), or null when the size is unknown. */
export function solarPercentOfCapacity(
  live: Pick<LiveEnergy, 'solar'>,
  profile: Pick<EnergyProfile, 'solar_capacity_kwp'> | null | undefined,
): number | null {
  if (!profile || !(profile.solar_capacity_kwp > 0)) return null
  return Math.max(0, (live.solar.power_kw / profile.solar_capacity_kwp) * 100)
}

/** The reading is old enough that "right now" would be misleading. */
export const STALE_AFTER_MS = LIVE_MAX_AGE_MS
export function isStale(timestamp: string, now: Date = new Date(), maxAgeMs = STALE_AFTER_MS): boolean {
  const at = new Date(timestamp).getTime()
  if (Number.isNaN(at)) return true
  return now.getTime() - at > maxAgeMs
}

// ---------------------------------------------------------------------------------------------------------------------
// Appliances
// ---------------------------------------------------------------------------------------------------------------------

export type ApplianceRow = {
  id: string
  name: string
  ratedKw: number
  critical: boolean
  controllable: boolean
  state: { kind: 'not_metered' } | { kind: 'metered'; running: boolean; kw: number }
}

/**
 * Data sources whose per-device readings are modelled, not measured. The simulator invents device states from a
 * generic catalog (a cycling fridge, a washer schedule), so showing them as fact would be false ("Refrigerator off").
 */
const MODELLED_DEVICE_SOURCES = new Set(['simulator', 'synthetic', 'demo', 'test'])

/**
 * The appliances the owner told us about (profile), with a real state only when a measured reading for that exact
 * device exists. Volta meters the whole home, not individual appliances, so the default is "not metered".
 */
export function applianceRows(
  profile: Pick<EnergyProfile, 'devices'> | null | undefined,
  live: Pick<LiveEnergy, 'data_source' | 'devices'> | null | undefined,
): ApplianceRow[] {
  if (!profile) return []
  const measured =
    live && !MODELLED_DEVICE_SOURCES.has(live.data_source.toLowerCase())
      ? new Map(live.devices.map((d) => [d.device_id, d]))
      : new Map<string, LiveEnergy['devices'][number]>()
  return profile.devices
    .map((device): ApplianceRow => {
      const reading = measured.get(device.device_id)
      return {
        id: device.device_id,
        name: device.device_name,
        ratedKw: device.rated_power_kw,
        critical: device.critical,
        controllable: device.controllable,
        state: reading
          ? {
              kind: 'metered',
              running: reading.current_power_kw >= 0.01,
              kw: reading.current_power_kw,
            }
          : { kind: 'not_metered' },
      }
    })
    .sort((a, b) => Number(b.critical) - Number(a.critical) || b.ratedKw - a.ratedKw)
}
