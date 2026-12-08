import type { Automation } from '@/api/endpoints/automations'
import { ApiError } from '@/api/errors'

/** When a rule last fired and when its cooldown lets it fire again. */
export type FireTiming = {
  lastFiredAt: Date | null
  /** Set only while the cooldown is still running. */
  cooldownUntil: Date | null
}

const DEFAULT_COOLDOWN_SECONDS = 900 // the DSL's default when a rule does not set one

export function fireTiming(automation: Pick<Automation, 'last_fired_at' | 'rule'>, now = new Date()): FireTiming {
  const last = automation.last_fired_at ? new Date(automation.last_fired_at) : null
  if (!last || Number.isNaN(last.getTime())) return { lastFiredAt: null, cooldownUntil: null }
  const cooldown = automation.rule.cooldown_seconds ?? DEFAULT_COOLDOWN_SECONDS
  const until = new Date(last.getTime() + cooldown * 1000)
  return { lastFiredAt: last, cooldownUntil: until > now ? until : null }
}

/** How long a rule's condition must hold and how long it waits before repeating, in words. */
export function timingWords(automation: Pick<Automation, 'rule'>): string {
  const hold = automation.rule.for_seconds ?? 0
  const cooldown = automation.rule.cooldown_seconds ?? DEFAULT_COOLDOWN_SECONDS
  const minutes = (seconds: number) => `${Math.round(seconds / 60)} min`
  const holdText = hold > 0 ? `Condition must hold ${minutes(hold)}` : 'Fires on the first matching reading'
  return `${holdText} · waits ${minutes(cooldown)} before repeating`
}

/** One problem the server's rule validator found (`details.problems` of a 422 `automation_invalid`). */
export type RuleProblem = { code: string; path: string; message: string }

const FRIENDLY: Record<string, string> = {
  unknown_device: 'That device is not part of this home.',
  device_not_controllable: 'That device cannot be switched remotely.',
  critical_device_turn_off: 'Critical appliances can never be switched off by a rule.',
  metric_unavailable: 'Your system does not report one of these readings (for example, it has no battery).',
  threshold_out_of_range: 'A threshold is outside realistic limits for this reading.',
  condition_never_true: 'The condition can never be true, so the rule would never fire.',
  condition_branch_never_true: 'Part of the condition can never be true.',
  condition_always_true: 'The condition is always true, so it would fire all the time.',
  cooldown_too_short: 'The wait before repeating is too short.',
  repetition_unbounded: 'The rule would repeat too often in a day.',
  duplicate_rule_id: 'A rule with this name was just created. Try again.',
  schedule_window_empty: 'The time window starts and ends at the same time.',
  level_out_of_bounds: 'The level is outside the allowed range.',
  conflicting_actions: 'The rule switches the same device twice.',
}

/** The validator's problems from a failed create, in plain words (duplicates merged). Empty for any other error. */
export function serverProblems(error: unknown): string[] {
  if (!(error instanceof ApiError) || error.code !== 'automation_invalid') return []
  const raw = Array.isArray(error.details.problems) ? (error.details.problems as RuleProblem[]) : []
  return [...new Set(raw.map((p) => FRIENDLY[p.code] ?? p.message))]
}

/** What the server checked before it stored the rule: every one of these passed if the rule exists. */
export const SERVER_CHECKS = [
  'The device belongs to this home and can be switched remotely',
  'Critical appliances are never switched off',
  'Every reading used is one your system reports',
  'Thresholds are within realistic limits',
  'The condition can actually come true',
  'Repeats are limited by a wait time and a daily cap',
] as const

/** How much history a dry run replayed, e.g. "6 hours" or "7 days". */
export function historySpan(days: number | undefined): string {
  const value = days ?? 0
  if (value < 1) {
    const hours = Math.max(1, Math.round(value * 24))
    return `${hours} hour${hours === 1 ? '' : 's'}`
  }
  const whole = Math.round(value)
  return `${whole} day${whole === 1 ? '' : 's'}`
}
