import type {
  DailySummary,
  EnergyProfile,
  HourlyBucket,
  HourlySummary,
  LiveEnergy,
} from '@/api/endpoints/energy'
import type { Notification } from '@/api/endpoints/notifications'
import { calendarDayLabel, isoDateInZone } from '@/lib/dates'
import type { Freshness } from './freshness'
import {
  backupHoursAboveReserve,
  batteryFlow,
  clockAfter,
  formatDuration,
  formatKwh,
  hasBattery,
  hasGrid,
  hoursToFull,
  isGridDown,
  storedKwh,
  type SystemKind,
} from './systemView'
import { buildWeekSeries, type DayInput, type WeekBar } from './weekSeries'

/**
 * Pure helpers for the Overview screen ("How is my day going?"): energy over time, never instantaneous power.
 * Every number here comes straight from the daily / hourly / live API responses — nothing is estimated or invented.
 */

/** Below this many kWh in a day or an hour, an energy total is sensor noise and treated as zero. */
export const ENERGY_EPSILON_KWH = 0.05

/** The number part of `formatKwh` (same rounding), for tiles that render the unit separately. */
export const kwhNumber = (kwh: number) => formatKwh(kwh).replace(/ kWh$/, '')

const hasReadings = (daily: DailySummary | null | undefined): daily is DailySummary =>
  !!daily && daily.reading_count > 0

// ---------------------------------------------------------------------------------------------------------------
// Today tiles

export type GridToday = {
  importKwh: number
  exportKwh: number
  /** |import − export|; direction says which way. */
  netKwh: number
  netDirection: 'import' | 'export' | 'balanced'
}

/**
 * Today's grid exchange. The rupee value of exports is part of the savings figure (one tile, from the backend), so
 * it is deliberately not repeated here.
 */
export function gridToday(daily: DailySummary | null | undefined): GridToday | null {
  if (!hasReadings(daily)) return null
  const importKwh = Math.max(0, daily.grid_import_kwh)
  const exportKwh = Math.max(0, daily.grid_export_kwh)
  const net = importKwh - exportKwh
  return {
    importKwh,
    exportKwh,
    netKwh: Math.abs(net),
    netDirection: Math.abs(net) < ENERGY_EPSILON_KWH ? 'balanced' : net > 0 ? 'import' : 'export',
  }
}

export function gridNetText(grid: GridToday): string {
  if (grid.netDirection === 'balanced') return 'Imported and exported about the same'
  return grid.netDirection === 'import'
    ? `Net import ${formatKwh(grid.netKwh)}`
    : `Net export ${formatKwh(grid.netKwh)}`
}

export type BatteryToday = { chargedKwh: number; dischargedKwh: number }

export function batteryToday(daily: DailySummary | null | undefined): BatteryToday | null {
  if (!hasReadings(daily)) return null
  return {
    chargedKwh: Math.max(0, daily.battery_charge_kwh),
    dischargedKwh: Math.max(0, daily.battery_discharge_kwh),
  }
}

export type BatteryOutlook =
  | { kind: 'unknown' }
  | { kind: 'at_reserve'; reservePct: number }
  /** `until` is null when the answer is more than a day away (a clock time would be ambiguous). */
  | { kind: 'lasts'; hours: number; until: string | null; reservePct: number }
  /** Not carrying the home (idle, grid present): how much stored energy sits above the reserve. */
  | { kind: 'holding'; aboveReserveKwh: number; reservePct: number }
  | { kind: 'charging'; hours: number; until: string | null }
  | { kind: 'full' }

/**
 * When it will be full while charging; how long it carries the home before reaching its reserve, but only while it
 * actually is (discharging, or a grid outage) — "lasts until 05:40" for an idle battery on a grid-powered home is a
 * hypothetical that reads like a forecast. Otherwise how much energy it holds above the reserve.
 * Uses the shared systemView rules (stored energy is total; reserve subtracted).
 */
export function batteryOutlook(
  live: LiveEnergy | undefined,
  profile:
    | Pick<EnergyProfile, 'battery_present' | 'battery_capacity_kwh' | 'battery_minimum_soc_percent'>
    | null
    | undefined,
  now: Date,
  timeZone?: string,
): BatteryOutlook {
  if (!live || !profile?.battery_present || profile.battery_capacity_kwh <= 0) return { kind: 'unknown' }
  const flow = batteryFlow(live)
  if (flow.state === 'charging') {
    const hours = hoursToFull(live, profile)
    if (hours === null) return { kind: 'unknown' }
    if (hours * 60 < 1) return { kind: 'full' }
    return { kind: 'charging', hours, until: hours <= 24 ? clockAfter(hours, now, timeZone) : null }
  }
  const hours = backupHoursAboveReserve(live, profile)
  if (hours === null) return { kind: 'unknown' }
  const reservePct = profile.battery_minimum_soc_percent
  if (hours * 60 < 1) return { kind: 'at_reserve', reservePct }
  if (flow.state !== 'discharging' && !isGridDown(live)) {
    const reserveKwh = (profile.battery_capacity_kwh * reservePct) / 100
    // backupHoursAboveReserve already returned null when the stored energy is unknown.
    const stored = storedKwh(live.battery, profile.battery_capacity_kwh) ?? reserveKwh
    return { kind: 'holding', aboveReserveKwh: Math.max(0, stored - reserveKwh), reservePct }
  }
  return { kind: 'lasts', hours, until: hours <= 24 ? clockAfter(hours, now, timeZone) : null, reservePct }
}

export function batteryOutlookText(outlook: BatteryOutlook): string | null {
  switch (outlook.kind) {
    case 'unknown':
      return null
    case 'full':
      return 'Full'
    case 'at_reserve':
      return `At the ${Math.round(outlook.reservePct)}% reserve`
    case 'charging':
      return outlook.until
        ? `Full by ~${outlook.until} at this rate`
        : `Full in ${formatDuration(outlook.hours)} at this rate`
    case 'lasts':
      return outlook.until
        ? `Lasts until ~${outlook.until} at current use`
        : `Over 24 h above reserve at current use`
    case 'holding':
      return `Holding ${formatKwh(outlook.aboveReserveKwh)} above the ${Math.round(outlook.reservePct)}% reserve`
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Header: health and greeting

/** The slice of the live reading the health badge needs (select exactly this to avoid re-rendering on every tick). */
export type HealthInput = {
  grid: Pick<LiveEnergy['grid'], 'status' | 'available'>
  battery: Pick<LiveEnergy['battery'], 'fault_code'>
  energy_balance_valid: boolean
}

export const selectHealthInput = (live: LiveEnergy): HealthInput => ({
  grid: { status: live.grid.status, available: live.grid.available },
  battery: { fault_code: live.battery.fault_code },
  energy_balance_valid: live.energy_balance_valid,
})

export type SystemHealth = {
  tone: 'green' | 'orange' | 'red'
  label: string
  /** Pulse the dot only when the data is live and nothing is wrong. */
  pulse: boolean
}

/**
 * One honest status for the page header. Old data is never "healthy" (we cannot know), so freshness comes first;
 * then a grid outage, then a battery fault or readings that do not add up.
 */
export function systemHealth({
  freshness,
  live,
  kind,
}: {
  freshness: Pick<Freshness, 'state' | 'label'>
  live: HealthInput | null | undefined
  kind: SystemKind | null
}): SystemHealth | null {
  if (!live || freshness.state === 'waiting') return null
  if (freshness.state === 'offline') return { tone: 'red', label: freshness.label, pulse: false }
  if (freshness.state === 'stale') return { tone: 'orange', label: freshness.label, pulse: false }
  if (kind !== 'off_grid' && isGridDown(live)) return { tone: 'red', label: 'Grid outage', pulse: false }
  // A missing balance flag means "not checked", not a failure.
  if (live.battery.fault_code) return { tone: 'orange', label: 'Battery needs attention', pulse: false }
  if (live.energy_balance_valid === false) return { tone: 'orange', label: 'Readings need a check', pulse: false }
  return { tone: 'green', label: 'System healthy', pulse: true }
}

/** "Good evening, Asha." on the home's clock; just "Good evening." when no usable name is on the account. */
export function homeGreeting(name: string | null | undefined, now: Date, timeZone: string): string {
  let hour: number
  try {
    hour = Number(
      new Intl.DateTimeFormat('en-GB', { hour: '2-digit', hourCycle: 'h23', timeZone }).format(now),
    )
  } catch {
    hour = now.getHours()
  }
  const part = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const first = (name ?? '').trim().split(/\s+/)[0]
  return first ? `${part}, ${first}.` : `${part}.`
}

// ---------------------------------------------------------------------------------------------------------------
// 7-day chart

export type WeekEnergyDay = WeekBar & {
  /** Home consumption kWh for days with data, else null. */
  homeKwh: number | null
  importKwh: number | null
  exportKwh: number | null
  /** Solar + home sentence for screen readers / tooltips. */
  energyDescription: string
  /** Import + export sentence (grid homes). */
  gridDescription: string
}

export type WeekEnergy = {
  days: WeekEnergyDay[]
  /** Shared scale for solar and home bars (0 when nothing has data). */
  maxEnergyKwh: number
  /** Shared scale for import and export bars. */
  maxGridKwh: number
  hasPartial: boolean
  hasNoData: boolean
  helper: string | null
  daysWithData: number
}

const fmt = (kwh: number) => formatKwh(kwh)

export function buildWeekEnergy(days: readonly DayInput[], today: string): WeekEnergy {
  const series = buildWeekSeries(days, today)
  const out = series.bars.map<WeekEnergyDay>((bar, i) => {
    const summary = days[i]!.summary
    const has = bar.kwh !== null && !!summary
    const homeKwh = has ? Math.max(0, summary.home_consumption_kwh) : null
    const importKwh = has ? Math.max(0, summary.grid_import_kwh) : null
    const exportKwh = has ? Math.max(0, summary.grid_export_kwh) : null
    const day = `${calendarDayLabel(bar.date)}${bar.isToday ? ' (today so far)' : ''}`
    const partial = bar.state === 'partial' ? ', partial day' : ''
    const fallback = bar.description
    return {
      ...bar,
      homeKwh,
      importKwh,
      exportKwh,
      energyDescription: has
        ? `${day}: solar ${fmt(bar.kwh!)}, home used ${fmt(homeKwh!)}${partial}`
        : fallback,
      gridDescription: has
        ? `${day}: imported ${fmt(importKwh!)}, exported ${fmt(exportKwh!)}${partial}`
        : fallback,
    }
  })
  return {
    days: out,
    maxEnergyKwh: Math.max(0, ...out.flatMap((d) => [d.kwh ?? 0, d.homeKwh ?? 0])),
    maxGridKwh: Math.max(0, ...out.flatMap((d) => [d.importKwh ?? 0, d.exportKwh ?? 0])),
    hasPartial: series.hasPartial,
    hasNoData: series.hasNoData,
    helper: series.helper,
    daysWithData: series.daysWithData,
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Today at a glance

export type TimelineTone = 'solar' | 'battery' | 'grid' | 'home' | 'gap' | 'alert'

export type TimelineEvent = {
  /** Epoch ms, for ordering. */
  at: number
  /** "06:00" on the home's clock. */
  time: string
  title: string
  detail?: string
  tone: TimelineTone
}

const HOUR_MS = 3_600_000
/** A home-use hour is a "peak" only when it is at least this many times the day's hourly average. */
const HOME_PEAK_FACTOR = 1.25

const clockFormats = new Map<string, Intl.DateTimeFormat>()

/** "06:00" for an instant on the clock of `timeZone` (24 h, never "24:00"). */
export function clockInZone(ms: number, timeZone: string): string {
  let format = clockFormats.get(timeZone)
  if (!format) {
    try {
      format = new Intl.DateTimeFormat('en-GB', {
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
        timeZone,
      })
    } catch {
      format = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
    }
    clockFormats.set(timeZone, format)
  }
  return format.format(new Date(ms))
}

type Bucket = HourlyBucket & { at: number }

/**
 * An honest event list for today, built only from what hourly energy totals can show:
 * when solar / battery charging / export began, the best solar hour, the busiest home hour, when the battery took
 * over in the evening, and gaps in the data. Hourly data holds energies, not state of charge, so there are no SoC
 * events. A "started" event is only claimed when the hour before it has data showing it had not started yet.
 */
export function todayTimeline({
  hourly,
  kind,
  now,
  notifications = [],
}: {
  hourly: HourlySummary | null | undefined
  kind: SystemKind | null
  now: Date
  notifications?: readonly Notification[]
}): TimelineEvent[] {
  if (!hourly) return []
  const tz = hourly.timezone
  const events: TimelineEvent[] = []
  const push = (at: number, title: string, tone: TimelineTone, detail?: string) =>
    events.push({ at, time: clockInZone(at, tz), title, tone, detail })

  const buckets: Bucket[] = hourly.buckets
    .filter((b) => b.reading_count > 0)
    .map((b) => ({ ...b, at: new Date(b.hour_start).getTime() }))
    .filter((b) => Number.isFinite(b.at))
    .sort((a, b) => a.at - b.at)

  if (buckets.length) {
    const byHour = new Set(buckets.map((b) => b.at))
    const knownBefore = (b: Bucket) => byHour.has(b.at - HOUR_MS)
    const range = (b: Bucket) => `${clockInZone(b.at, tz)} and ${clockInZone(b.at + HOUR_MS, tz)}`

    // Data gaps.
    const first = buckets[0]!
    if (clockInZone(first.at, tz) !== '00:00') {
      push(first.at, 'Readings start', 'gap', 'No data stored earlier today')
    }
    for (let i = 1; i < buckets.length; i += 1) {
      const prevEnd = buckets[i - 1]!.at + HOUR_MS
      if (buckets[i]!.at > prevEnd) {
        push(prevEnd, 'No data', 'gap', `Gap until ${clockInZone(buckets[i]!.at, tz)}`)
      }
    }
    const lastEnd = buckets.at(-1)!.at + HOUR_MS
    if (now.getTime() - lastEnd >= HOUR_MS) {
      push(lastEnd, 'No data since', 'gap', 'Waiting for new readings')
    }

    const firstWhere = (pick: (b: Bucket) => number) => {
      const hit = buckets.find((b) => pick(b) >= ENERGY_EPSILON_KWH)
      if (!hit || !knownBefore(hit)) return null
      return hit
    }
    const peakOf = (pick: (b: Bucket) => number) =>
      buckets.reduce<Bucket | null>((best, b) => (pick(b) > (best ? pick(best) : 0) ? b : best), null)

    const solarStart = firstWhere((b) => b.solar_generation_kwh)
    if (solarStart) push(solarStart.at, 'Solar started generating', 'solar')

    const solarPeak = peakOf((b) => b.solar_generation_kwh)
    if (solarPeak && solarPeak.solar_generation_kwh >= ENERGY_EPSILON_KWH) {
      push(
        solarPeak.at,
        'Best solar hour so far',
        'solar',
        `${formatKwh(solarPeak.solar_generation_kwh)} between ${range(solarPeak)}`,
      )
    }

    if (hasBattery(kind)) {
      const chargeStart = firstWhere((b) => b.battery_charge_kwh)
      if (chargeStart) push(chargeStart.at, 'Battery started charging', 'battery')
      // After the solar peak, the first hour where the battery gives more than it takes.
      if (solarPeak) {
        const takeover = buckets.find(
          (b) =>
            b.at > solarPeak.at &&
            b.battery_discharge_kwh >= ENERGY_EPSILON_KWH &&
            b.battery_discharge_kwh > b.battery_charge_kwh,
        )
        if (takeover && byHour.has(takeover.at - HOUR_MS)) {
          const prev = buckets.find((b) => b.at === takeover.at - HOUR_MS)!
          if (prev.battery_discharge_kwh <= prev.battery_charge_kwh) {
            push(takeover.at, 'Battery began powering the home', 'battery')
          }
        }
      }
    }

    if (hasGrid(kind)) {
      const exportStart = firstWhere((b) => b.grid_export_kwh)
      if (exportStart) push(exportStart.at, 'Started exporting to the grid', 'grid')
    }

    // Only worth calling out when one hour clearly stands above the day's average (not a flat-use tie).
    const homePeak = peakOf((b) => b.home_consumption_kwh)
    const homeAverage = buckets.reduce((sum, b) => sum + b.home_consumption_kwh, 0) / buckets.length
    if (
      homePeak &&
      homePeak.home_consumption_kwh >= ENERGY_EPSILON_KWH &&
      homePeak.home_consumption_kwh >= homeAverage * HOME_PEAK_FACTOR
    ) {
      push(
        homePeak.at,
        'Highest home use so far',
        'home',
        `${formatKwh(homePeak.home_consumption_kwh)} between ${range(homePeak)}`,
      )
    }
  }

  for (const n of notifications) {
    const at = new Date(n.created_at).getTime()
    if (!Number.isFinite(at) || isoDateInZone(new Date(at), tz) !== hourly.date) continue
    push(at, n.title, 'alert', n.body || undefined)
  }

  return events.sort((a, b) => a.at - b.at)
}
