import type { Condition, Rule } from '@/api/endpoints/automations'

/**
 * The guided rule builder: a small draft the form edits, turned into the server's rule DSL.
 *
 * The trigger depends on the home's system, because the server refuses a metric the home cannot report
 * (an on-grid home has no battery, so `battery.soc_percent` is rejected as `metric_unavailable`):
 *   on-grid  → power exported to the grid ≥ the device's rated power
 *   hybrid   → export + battery charging ≥ rated power, and battery ≥ the floor
 *   off-grid → solar − home load ≥ rated power, and battery ≥ the floor
 * "For N minutes" (for_seconds) keeps a passing cloud from triggering it; the cooldown stops repeat suggestions.
 */

export type SystemKind = 'on_grid' | 'hybrid' | 'off_grid'
export type TriggerKind = 'surplus' | 'battery_above' | 'battery_below'
export type TimeWindow = { start: string; end: string }

export type RuleDraft = {
  name: string
  /** True once the user typed a name; generated names follow the draft until then. */
  nameEdited: boolean
  trigger: TriggerKind
  /** Battery % for battery_above / battery_below. */
  socThreshold: number
  /** Battery must stay at or above this for a surplus rule on a battery home. */
  socFloor: number
  device: string
  action: 'turn_on' | 'turn_off'
  durationMinutes: number
  maxPerDay: number
  forMinutes: number
  cooldownMinutes: number
  window: TimeWindow | null
}

export type HomeSystem = {
  kind: SystemKind
  batteryReserve: number
  /**
   * False when the home has a battery but its inverter does not report the battery level (live `soc_percent` is
   * null): no rule can then depend on the level. Omitted = reported.
   */
  socReported?: boolean
}

export type BuilderDevice = {
  id: string
  name: string
  type: string
  ratedKw: number
  critical: boolean
}

export const DEFAULT_FOR_MINUTES = 5
export const DEFAULT_COOLDOWN_MINUTES = 60
export const MIN_SURPLUS_KW = 0.1

export const DEFAULT_DRAFT: RuleDraft = {
  name: '',
  nameEdited: false,
  trigger: 'surplus',
  socThreshold: 80,
  socFloor: 30,
  device: '',
  action: 'turn_on',
  durationMinutes: 30,
  maxPerDay: 1,
  forMinutes: DEFAULT_FOR_MINUTES,
  cooldownMinutes: DEFAULT_COOLDOWN_MINUTES,
  window: null,
}

// --- system -------------------------------------------------------------------------------------------

/** Read the onboarding system type ("On-grid", "Hybrid", "Off-grid"). A home without a battery is on-grid for rules. */
export function systemKind(systemType: string | null | undefined, batteryPresent: boolean): SystemKind {
  if (!batteryPresent) return 'on_grid'
  const value = (systemType ?? '').toLowerCase().replace(/[\s_-]/g, '')
  if (value.startsWith('offgrid')) return 'off_grid'
  if (value.startsWith('ongrid')) return 'on_grid'
  return 'hybrid'
}

export const hasBattery = (kind: SystemKind) => kind !== 'on_grid'

/** A battery home whose inverter reports the battery level: only then can a rule use it. */
export const usesBatteryLevel = (system: Pick<HomeSystem, 'kind' | 'socReported'>) =>
  hasBattery(system.kind) && system.socReported !== false

/** Triggers a home can use: battery triggers need a battery whose level the inverter reports. */
export const availableTriggers = (kind: SystemKind, socReported = true): TriggerKind[] =>
  usesBatteryLevel({ kind, socReported }) ? ['surplus', 'battery_above', 'battery_below'] : ['surplus']

/** A device's rated power as a usable threshold: at least 0.1 kW (a 0 kW threshold is always true), 2 decimals. */
export const surplusKw = (device: BuilderDevice | undefined) =>
  Math.max(MIN_SURPLUS_KW, Math.round((device?.ratedKw ?? 0) * 100) / 100)

// --- trigger and rule ---------------------------------------------------------------------------------

const compare = (metric: string, op: '>=' | '<=', value: number): Condition => ({ kind: 'compare', metric, op, value })

export function buildTrigger(draft: RuleDraft, system: HomeSystem, device: BuilderDevice | undefined): Condition {
  const trigger = usesBatteryLevel(system) ? draft.trigger : 'surplus'
  if (trigger === 'battery_above') return compare('battery.soc_percent', '>=', draft.socThreshold)
  if (trigger === 'battery_below') return compare('battery.soc_percent', '<=', draft.socThreshold)
  const kw = surplusKw(device)
  if (system.kind === 'on_grid') return compare('grid.export_kw', '>=', kw)
  const spare =
    system.kind === 'hybrid'
      ? compare('surplus.export_and_charge_kw', '>=', kw)
      : compare('surplus.solar_minus_load_kw', '>=', kw)
  // Without a reported level the floor could never be checked (the server rejects the metric), so it is left out.
  if (!usesBatteryLevel(system)) return spare
  return { kind: 'all', conditions: [spare, compare('battery.soc_percent', '>=', draft.socFloor)] }
}

const slug = (value: string) =>
  value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40) || 'rule'

/** Characters the server accepts in a rule name. */
const cleanName = (value: string) =>
  value
    .replace(/[^\p{L}\p{M}\p{N} \-_.,:;()'/&%+!?]/gu, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 80)

export function generatedName(draft: RuleDraft, deviceName: string | undefined): string {
  const device = deviceName?.trim() || 'Appliance'
  const verb = draft.action === 'turn_on' ? 'on' : 'off'
  const when =
    draft.trigger === 'battery_above'
      ? `above ${draft.socThreshold}% battery`
      : draft.trigger === 'battery_below'
        ? `below ${draft.socThreshold}% battery`
        : 'spare solar'
  return cleanName(`${device} ${verb} ${draft.trigger === 'surplus' ? 'with' : 'when'} ${when}`)
}

export const draftName = (draft: RuleDraft, deviceName: string | undefined) =>
  (draft.nameEdited && cleanName(draft.name)) || generatedName(draft, deviceName)

export function buildRule(
  draft: RuleDraft,
  system: HomeSystem,
  device: BuilderDevice | undefined,
  suffix = Date.now().toString(36),
  timezone = 'Asia/Kolkata',
): Rule {
  const name = draftName(draft, device?.name)
  return {
    dsl_version: '1.0',
    id: `${slug(name)}-${suffix}`.slice(0, 64),
    name,
    enabled: true,
    timezone,
    trigger: buildTrigger(draft, system, device),
    for_seconds: Math.round(draft.forMinutes * 60),
    cooldown_seconds: Math.round(draft.cooldownMinutes * 60),
    max_fires_per_day: draft.maxPerDay,
    ...(draft.window ? { schedule: { windows: [draft.window] } } : {}),
    actions: [
      {
        kind: 'propose_device_action',
        action: draft.action,
        device: draft.device,
        ...(draft.action === 'turn_on' ? { duration_minutes: draft.durationMinutes } : {}),
      },
    ],
  }
}

// --- plain words ----------------------------------------------------------------------------------------

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export function describeTrigger(draft: RuleDraft, system: HomeSystem, device: BuilderDevice | undefined): string {
  const trigger = usesBatteryLevel(system) ? draft.trigger : 'surplus'
  if (trigger === 'battery_above') return `the battery is at ${draft.socThreshold}% or more`
  if (trigger === 'battery_below') return `the battery is at ${draft.socThreshold}% or less`
  const kw = `${surplusKw(device)} kW`
  if (system.kind === 'on_grid') return `you are exporting at least ${kw} to the grid`
  const spare =
    system.kind === 'hybrid'
      ? `spare solar (export plus battery charging) is at least ${kw}`
      : `solar exceeds your home's use by at least ${kw}`
  if (!usesBatteryLevel(system)) return spare
  return `${spare} and the battery is at ${draft.socFloor}% or more`
}

export function describeWindow(window: TimeWindow | null) {
  return window ? `between ${window.start} and ${window.end}` : 'at any time of day'
}

export function describeDraft(draft: RuleDraft, system: HomeSystem, device: BuilderDevice | undefined) {
  const name = (device?.name ?? 'device').toLowerCase()
  const hold = draft.forMinutes > 0 ? ` for ${plural(draft.forMinutes, 'minute')}` : ''
  const then =
    draft.action === 'turn_on'
      ? `suggest turning on the ${name} for ${plural(draft.durationMinutes, 'minute')}`
      : `suggest turning off the ${name}`
  return (
    `When ${describeTrigger(draft, system, device)}${hold}, ${describeWindow(draft.window)}, Volta will ${then}. ` +
    `Nothing switches until you confirm. At most ${plural(draft.maxPerDay, 'time')} a day, ` +
    `and not again within ${plural(draft.cooldownMinutes, 'minute')}.`
  )
}
