import type { EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { isReported } from '@/features/energy/reported'
import { formatDuration } from '@/features/energy/systemView'

/** Battery → AC conversion losses of a typical hybrid inverter. */
export const INVERTER_EFFICIENCY = 0.9
/** The inverter's own draw while it runs the home from the battery. */
export const INVERTER_IDLE_KW = 0.05
/** Beyond a day the estimate means "plenty"; a precise number would only pretend. */
export const BACKUP_DISPLAY_CAP_HOURS = 24

type ProfileDevice = EnergyProfile['devices'][number]

export type OutagePlan =
  | { kind: 'no_battery' }
  /** A battery is installed but the inverter does not report its level: no estimate rather than a fake "0 h". */
  | { kind: 'level_unknown'; reservePercent: number }
  | {
      kind: 'battery'
      socPercent: number
      reservePercent: number
      usableKwh: number
      loadKw: number
      /** "critical_devices": the rated kW of appliances marked essential; "measured": the home's present load. */
      loadSource: 'critical_devices' | 'measured'
      hours: number
      /** Backup / EPS rating the critical load is compared with (the inverter's rating), when known. */
      ratingKw: number | null
      overRating: boolean
      /** A hybrid home's panels keep charging the battery in daylight during a cut, so backup stretches further. */
      daytimePv: boolean
      essentials: ProfileDevice[]
      others: ProfileDevice[]
    }

export const clampPercent = (value: number) => Math.min(100, Math.max(0, Number.isFinite(value) ? value : 0))

/**
 * Backup for a power cut, honestly:
 * hours = usable energy above the reserve × inverter efficiency ÷ (critical load + inverter idle draw).
 * The reserve is the profile's `battery_minimum_soc_percent`, the same number the backend alerts use.
 * Returns null until both the live reading and the profile have loaded; `level_unknown` when the inverter does not
 * report the battery level (null is never treated as an empty battery).
 */
export function outagePlan(
  live: Pick<LiveEnergy, 'battery' | 'load'> | null | undefined,
  profile:
    | Pick<
        EnergyProfile,
        | 'battery_present'
        | 'battery_capacity_kwh'
        | 'battery_minimum_soc_percent'
        | 'devices'
        | 'inverter_capacity_kw'
        | 'grid_available'
        | 'solar_capacity_kwp'
      >
    | null
    | undefined,
): OutagePlan | null {
  if (!profile) return null
  if (!profile.battery_present || profile.battery_capacity_kwh <= 0) return { kind: 'no_battery' }
  if (!live) return null
  const reservePercent = clampPercent(profile.battery_minimum_soc_percent)
  if (!isReported(live.battery.soc_percent)) return { kind: 'level_unknown', reservePercent }
  const socPercent = clampPercent(live.battery.soc_percent)
  const usableKwh = (profile.battery_capacity_kwh * Math.max(0, socPercent - reservePercent)) / 100
  const essentials = profile.devices.filter((d) => d.critical)
  const others = profile.devices.filter((d) => !d.critical)
  const criticalKw = essentials.reduce((sum, d) => sum + Math.max(0, d.rated_power_kw), 0)
  const loadSource = criticalKw > 0 ? 'critical_devices' : 'measured'
  const loadKw = loadSource === 'critical_devices' ? criticalKw : Math.max(0, live.load.power_kw)
  const hours = (usableKwh * INVERTER_EFFICIENCY) / (loadKw + INVERTER_IDLE_KW)
  const ratingKw = profile.inverter_capacity_kw > 0 ? profile.inverter_capacity_kw : null
  return {
    kind: 'battery',
    socPercent,
    reservePercent,
    usableKwh,
    loadKw,
    loadSource,
    hours,
    ratingKw,
    overRating: ratingKw !== null && loadKw > ratingKw,
    daytimePv: profile.grid_available && profile.solar_capacity_kwp > 0,
    essentials,
    others,
  }
}

/** "3 h 20 m", or "24 h+" beyond a day. */
export function formatBackup(hours: number | null): string {
  if (hours !== null && Number.isFinite(hours) && hours >= BACKUP_DISPLAY_CAP_HOURS) return `${BACKUP_DISPLAY_CAP_HOURS} h+`
  return formatDuration(hours)
}

export type ProjectionPoint = { x: number; y: number }

/**
 * Straight-line battery level from now to the reserve over the backup window (capped at a day), `steps` + 1 points,
 * with clock labels for the x-axis.
 */
export function projection(
  plan: Extract<OutagePlan, { kind: 'battery' }>,
  now: Date,
  timeZone?: string,
  steps = 12,
): { points: ProjectionPoint[]; labels: string[] } {
  const span = Math.min(plan.hours, BACKUP_DISPLAY_CAP_HOURS)
  const drop = plan.hours > 0 ? (plan.socPercent - plan.reservePercent) * (span / plan.hours) : 0
  const points = Array.from({ length: steps + 1 }, (_, i) => ({
    x: i,
    y: clampPercent(plan.socPercent - (drop * i) / steps),
  }))
  const format = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone })
  const labelAt = (i: number) => format.format(new Date(now.getTime() + ((span * i) / steps) * 3_600_000))
  const labels = [0, steps / 4, steps / 2, (3 * steps) / 4, steps].map((i) => labelAt(i))
  return { points, labels }
}
