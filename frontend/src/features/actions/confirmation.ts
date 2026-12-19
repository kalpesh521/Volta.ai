/**
 * Pure helpers for the device-action confirmation card.
 *
 * The backend reports each safety check as a string (see
 * backend/app/agents_platform/agents/device_action/safety.py `_checks`):
 *   pass | fail | not_applicable for most checks, and for `kill_switch`
 *   off (device control allowed) | blocked (device control switched off).
 */
import { asUtc } from '@/lib/dates'

export type CheckStatus = 'pass' | 'fail' | 'not_applicable' | 'blocked' | 'off'

/** How a check is shown: a green tick, a red stop, or not at all. */
export type CheckOutcome = 'ok' | 'failed' | 'hidden'

export type CheckRow = { key: string; label: string; outcome: Exclude<CheckOutcome, 'hidden'> }

const STATUSES: ReadonlySet<string> = new Set(['pass', 'fail', 'not_applicable', 'blocked', 'off'])

export function isCheckStatus(value: unknown): value is CheckStatus {
  return typeof value === 'string' && STATUSES.has(value)
}

export function checkOutcome(status: unknown): CheckOutcome {
  if (status === 'pass' || status === 'off') return 'ok'
  if (status === 'fail' || status === 'blocked') return 'failed'
  // not_applicable, and anything we do not recognise, is not shown as a pass.
  return 'hidden'
}

/** Homeowner-facing wording for each check key the backend sends. */
const CHECK_LABELS: Record<string, string> = {
  rbac: "You're allowed to control this",
  prompt_injection: 'Request looks genuine',
  critical_device: 'Not an essential device',
  device_controllable: 'This device can be switched remotely',
  telemetry_freshness: 'Live readings are up to date',
  grid_outage: 'Grid supply is normal',
  duplicate_action: 'Not already requested',
  kill_switch: 'Remote control is switched on',
  battery_reserve: 'Battery stays above reserve',
  device_power: 'Within inverter capacity',
  level_bounds: 'Level is within the allowed range',
}

export function checkLabel(key: string): string {
  return CHECK_LABELS[key] ?? 'Safety check'
}

/** Visible rows in a stable order: failures first, then passes; not-applicable checks are left out. */
export function checkRows(checks: Record<string, unknown>): CheckRow[] {
  const rows: CheckRow[] = []
  for (const [key, status] of Object.entries(checks)) {
    const outcome = checkOutcome(status)
    if (outcome !== 'hidden') rows.push({ key, label: checkLabel(key), outcome })
  }
  return rows.sort((a, b) => (a.outcome === b.outcome ? 0 : a.outcome === 'failed' ? -1 : 1))
}

function formatPercent(level: number | null): string {
  return level == null ? '' : ` to ${Math.round(level)}%`
}

/** The confirm button's wording for the backend commands (device_action/parse.py: on | off | set_level | schedule). */
export function confirmLabel(command: string | null, levelPercent: number | null): string {
  switch (command) {
    case 'on':
      return 'Yes, turn it on'
    case 'off':
      return 'Yes, turn it off'
    case 'set_level':
      return `Yes, set it${formatPercent(levelPercent)}`
    case 'schedule':
      return 'Yes, schedule it'
    default:
      return 'Yes, go ahead'
  }
}

function deviceName(device: string | null): string {
  return device ? device.replaceAll('_', ' ') : 'device'
}

/** The card heading, e.g. "Turn off water heater" or "Set EV charger to 60%". */
export function actionTitle(command: string | null, device: string | null, levelPercent: number | null): string {
  const name = deviceName(device)
  switch (command) {
    case 'on':
      return `Turn on ${name}`
    case 'off':
      return `Turn off ${name}`
    case 'set_level':
      return `Set ${name}${formatPercent(levelPercent)}`
    case 'schedule':
      return `Schedule ${name}`
    default:
      return `Change ${name}`
  }
}

/** Milliseconds left until the server's deadline, never negative; 0 when there is no deadline. */
export function remainingMs(expiresAt: string | null, now: number): number {
  if (!expiresAt) return 0
  const deadline = Date.parse(asUtc(expiresAt))
  return Number.isFinite(deadline) ? Math.max(0, deadline - now) : 0
}

/** Fraction of the confirmation window still left, 0..1, for the countdown ring. */
export function remainingFraction(remaining: number, windowMs: number): number {
  if (windowMs <= 0) return 0
  return Math.min(1, Math.max(0, remaining / windowMs))
}

/**
 * The status line under a sent action. `queued` means the command is on its way and the device has not answered yet;
 * `applied` and `failed` are what the device itself reported (or `failed` when it never answered in time). The reason
 * for a failure is the proposal's `message`, which the card shows above this line.
 */
export type OutcomeNotice = { tone: 'pending' | 'success' | 'danger'; text: string }

export function outcomeNotice(status: string): OutcomeNotice | null {
  switch (status) {
    case 'queued':
      return { tone: 'pending', text: 'Sent. Waiting for the device to confirm…' }
    case 'applied':
      return { tone: 'success', text: 'Done. The device confirmed it.' }
    case 'failed':
      return { tone: 'danger', text: 'Not applied.' }
    default:
      return null
  }
}

/** How often a sent action is re-read until the device answers (the backend fails it after its ack timeout). */
export const OUTCOME_POLL_MS = 2000
/** Stop re-reading after this long even if it still says queued, so a lost answer never polls forever. */
export const OUTCOME_POLL_MAX_MS = 3 * 60 * 1000

export function shouldPollOutcome(status: string | undefined, startedAt: number, now: number): boolean {
  return status === 'queued' && now - startedAt < OUTCOME_POLL_MAX_MS
}
