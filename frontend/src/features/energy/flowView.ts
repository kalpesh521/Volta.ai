import type { DailySummary, EnergyProfile, HourlyBucket, HourlySummary, LiveEnergy } from '@/api/endpoints/energy'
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
import { MODELLED_SOURCES } from './reported'

/**
 * Pure presentation rules for the Live Flow screen, built on systemView so Live Flow and Overview never disagree.
 * Everything here is unit tested in flowView.test.ts.
 */

// ---------------------------------------------------------------------------------------------------------------------
// Today's power curve (hourly buckets → per-hour average kW)
// ---------------------------------------------------------------------------------------------------------------------

/**
 * Four series. Battery and grid are NET and signed, in the direction of the home: battery > 0 discharging into the
 * home, < 0 charging; grid > 0 importing, < 0 exporting. Two lines instead of four keeps the chart readable and
 * matches how the diagram shows them (one direction at a time).
 */
export type CurveKey = 'solar' | 'home' | 'battery' | 'grid'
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

const zero: CurveValues = { solar: 0, home: 0, battery: 0, grid: 0 }

const bucketKwh = (b: HourlyBucket): CurveValues => ({
  solar: b.solar_generation_kwh,
  home: b.home_consumption_kwh,
  battery: b.battery_discharge_kwh - b.battery_charge_kwh,
  grid: b.grid_import_kwh - b.grid_export_kwh,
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
 * kWh only covers part of the hour, so dividing by 1 h would show a false dip; instead we divide by the minutes the
 * readings account for (`covered_minutes`, the backend's sum of tick intervals, right for any logger cadence).
 * Older responses without coverage fall back to the elapsed minutes of the hour.
 */
export function buildPowerCurve(
  hourly: Pick<HourlySummary, 'timezone' | 'buckets'> | null | undefined,
  now: Date = new Date(),
): CurvePoint[] {
  if (!hourly) return []
  const timeZone = hourly.timezone
  return hourly.buckets.map((bucket, index) => {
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
    const measuredMinutes = Math.min(60, Math.max(1, covered !== undefined && covered > 0 ? covered : elapsed || 60))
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

export type TodayKwh = {
  solar: number
  home: number
  gridImport: number
  gridExport: number
  readingCount: number
}

/**
 * Today's energy totals for the Live Flow cards, from the SAME daily summary the Overview tiles read, so the two
 * screens can never show different "today" numbers. The live `grid.total_*_kwh` are lifetime meter counters and are
 * never used for today.
 */
export function todayFromDaily(daily: DailySummary | null | undefined): TodayKwh | null {
  if (!daily || daily.reading_count <= 0) return null
  return {
    solar: daily.solar_generation_kwh,
    home: daily.home_consumption_kwh,
    gridImport: daily.grid_import_kwh,
    gridExport: daily.grid_export_kwh,
    readingCount: daily.reading_count,
  }
}

/** Nice axis for a kW axis that always includes 0 (net battery/grid go below it). */
export function niceAxis(
  maxValue: number,
  tickCount = 4,
  minValue = 0,
): { min: number; max: number; ticks: number[] } {
  const top = Math.max(maxValue, 0.1)
  const bottom = Math.min(minValue, 0)
  const raw = (top - bottom) / tickCount
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * magnitude >= raw) ?? 10) * magnitude
  const max = step * Math.ceil(top / step)
  const min = bottom < 0 ? -step * Math.ceil(-bottom / step) : 0
  const ticks: number[] = []
  for (let v = min; v <= max + step / 1000; v += step) ticks.push(Number(v.toFixed(6)) || 0)
  return { min, max, ticks }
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
  /** Part of the battery's charging that comes from the grid (night/ToD charging). */
  gridToBatteryKw: number
  /** Solar the inverter is throttling away (battery full, zero-export meter). */
  curtailedKw: number
}

/**
 * Every node exchanges power with the inverter/bus in the middle: solar always flows in, the home always draws, the
 * battery and grid can go either way. Using the systemView flows keeps directions and magnitudes identical to Overview.
 * Parts the system type does not have are null (hidden), never shown as "0.00 kW idle". An unknown kind (the
 * profile failed to load) hides battery and grid too: guessing parts the home may not have is worse than a notice.
 */
const atLeastEpsilon = (kw: number | undefined) => (kw !== undefined && kw >= FLOW_EPSILON_KW ? kw : 0)

export function networkModel(live: LiveEnergy, kind: SystemKind | null): NetworkModel {
  const battery = hasBattery(kind) ? batteryFlow(live) : null
  const grid = hasGrid(kind) ? gridFlow(live, kind) : null
  return {
    kind,
    solarKw: atLeastEpsilon(live.solar.power_kw),
    homeKw: atLeastEpsilon(live.load.power_kw),
    battery,
    grid,
    unservedKw: atLeastEpsilon(live.flows?.unserved_load_kw),
    gridToBatteryKw:
      battery?.state === 'charging' && grid && grid.state !== 'outage'
        ? Math.min(battery.powerKw, atLeastEpsilon(live.flows?.grid_to_battery_kw))
        : 0,
    curtailedKw: atLeastEpsilon(live.flows?.solar_curtailed_kw),
  }
}

const kw2 = (kw: number) => `${kw.toFixed(2)} kW`

/** Plain-language list of what is flowing right now — the diagram's text alternative. */
export type NetworkPart = 'solar' | 'home' | 'battery' | 'grid' | 'unserved' | 'curtailed'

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
          : model.gridToBatteryKw > 0
            ? `The battery is charging at ${kw2(model.battery.powerKw)}, ${kw2(model.gridToBatteryKw)} of it from the grid.`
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
  if (model.curtailedKw > 0)
    lines.push({
      part: 'curtailed',
      text: `${kw2(model.curtailedKw)} of solar is being held back because nothing can use or store it.`,
    })
  if (model.unservedKw > 0)
    lines.push({ part: 'unserved', text: `${kw2(model.unservedKw)} of demand is not being met.` })
  return lines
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

/**
 * "62% of your 4.0 kWp array" plus context: heat, dust and inverter losses keep a healthy array near 75–80% of its
 * nameplate even at a clear noon, so 62% is not a fault.
 */
export const TYPICAL_PEAK_SHARE = '75 to 80%'
export function solarShareText(percent: number, capacityKwp: number): string {
  return `${Math.round(percent)}% of your ${capacityKwp.toFixed(1)} kWp array (a clear-sky peak is typically ${TYPICAL_PEAK_SHARE})`
}

/** Indian grid supply limits: 230 V ±10% and 50 Hz ±1%. */
export const GRID_VOLTAGE_RANGE_V = [207, 253] as const
export const GRID_FREQUENCY_RANGE_HZ = [49.5, 50.5] as const

export type RangeStatus = 'low' | 'ok' | 'high'

export function rangeStatus(value: number | null | undefined, [low, high]: readonly [number, number]): RangeStatus | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null
  return value < low ? 'low' : value > high ? 'high' : 'ok'
}

// ---------------------------------------------------------------------------------------------------------------------
// Health badge (freshness + whether the readings add up)
// ---------------------------------------------------------------------------------------------------------------------

export type FlowHealth = { tone: 'green' | 'orange' | 'red' | 'neutral'; label: string }

/**
 * The Live Flow header badge: freshness first (old data cannot be "balanced right now"), then whether the readings add
 * up — the old Power balance card, folded into one line that only speaks up when something is off.
 */
export function flowHealth(
  freshness: { state: 'waiting' | 'live' | 'stale' | 'offline'; label: string },
  balance: Pick<PowerBalance, 'balanced' | 'differenceKw'> | null,
  unservedKw = 0,
): FlowHealth {
  if (freshness.state === 'waiting') return { tone: 'neutral', label: freshness.label }
  if (freshness.state === 'offline') return { tone: 'red', label: freshness.label }
  if (freshness.state === 'stale') return { tone: 'orange', label: freshness.label }
  if (unservedKw > 0) return { tone: 'red', label: `${kw2(unservedKw)} of demand not met` }
  if (balance && !balance.balanced)
    return { tone: 'orange', label: `Readings off by ${kw2(Math.abs(balance.differenceKw))}` }
  return { tone: 'green', label: 'Live · readings add up' }
}

// ---------------------------------------------------------------------------------------------------------------------
// Appliances
// ---------------------------------------------------------------------------------------------------------------------

/** What a device is doing, from its reading: `standby` draws a trickle but is not running. */
export type DeviceActivity = 'on' | 'standby' | 'off'

export type ApplianceRow = {
  id: string
  name: string
  ratedKw: number
  critical: boolean
  controllable: boolean
  /**
   * `metered`: a measured reading for this exact device. `simulated`: a reading from a modelled source (the simulator),
   * shown but always labelled as simulated. `not_metered`: no reading for this device.
   */
  state:
    | { kind: 'not_metered' }
    | { kind: 'metered' | 'simulated'; activity: DeviceActivity; running: boolean; kw: number }
}

/**
 * Data sources whose per-device readings are modelled, not measured. The simulator invents device states from a
 * generic catalog (a cycling fridge, a washer schedule), so they are shown labelled "Simulated", never as measured fact.
 */
export const isModelledSource = (source: string | null | undefined) =>
  !!source && MODELLED_SOURCES.has(source.toLowerCase())

/** Whether any appliance has a measured (not simulated) reading. */
export const anyMetered = (rows: readonly ApplianceRow[]) => rows.some((row) => row.state.kind === 'metered')

/** Whether any appliance shows a simulated reading (the card then says so). */
export const anySimulated = (rows: readonly ApplianceRow[]) => rows.some((row) => row.state.kind === 'simulated')

function activityOf(reading: LiveEnergy['devices'][number]): DeviceActivity {
  const state = reading.current_state?.toLowerCase()
  if (state === 'on' || state === 'standby' || state === 'off') return state
  // Unknown device-specific states (e.g. "compressor_on") fall back to the power draw.
  return reading.current_power_kw >= 0.01 ? 'on' : 'off'
}

/**
 * Every appliance of the home with its current status: the devices on the owner's profile, plus any device the live
 * feed reports that the profile does not list. A reading from a modelled source is marked `simulated`.
 */
export function applianceRows(
  profile: Pick<EnergyProfile, 'devices'> | null | undefined,
  live: Pick<LiveEnergy, 'data_source' | 'devices'> | null | undefined,
): ApplianceRow[] {
  const readings = new Map((live?.devices ?? []).map((d) => [d.device_id, d]))
  const kind: 'metered' | 'simulated' = isModelledSource(live?.data_source) ? 'simulated' : 'metered'
  const stateOf = (id: string): ApplianceRow['state'] => {
    const reading = readings.get(id)
    if (!reading) return { kind: 'not_metered' }
    const activity = activityOf(reading)
    return { kind, activity, running: activity === 'on', kw: Math.max(0, reading.current_power_kw) }
  }
  const listed = profile?.devices ?? []
  const listedIds = new Set(listed.map((d) => d.device_id))
  const extra = (live?.devices ?? []).filter((d) => !listedIds.has(d.device_id))
  return [...listed, ...extra]
    .map(
      (device): ApplianceRow => ({
        id: device.device_id,
        name: device.device_name,
        ratedKw: device.rated_power_kw,
        critical: device.critical,
        controllable: device.controllable,
        state: stateOf(device.device_id),
      }),
    )
    .sort((a, b) => Number(b.critical) - Number(a.critical) || b.ratedKw - a.ratedKw)
}

/** The status text of one appliance row. */
export function applianceStatus(state: ApplianceRow['state'], formatKw: (kw: number) => string): string {
  if (state.kind === 'not_metered') return 'No reading'
  if (state.activity === 'on') return `On · ${formatKw(state.kw)}`
  return state.activity === 'standby' ? 'Standby' : 'Off'
}
