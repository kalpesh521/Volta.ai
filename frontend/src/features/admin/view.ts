/** Pure view logic for the operator page and its route guard. */
import { ApiError } from '@/api/errors'
import { PLAN_TIERS_ENABLED } from '@/lib/features'

/**
 * What the admin route does when the platform check fails: only a definite
 * "not signed in" (401) or "not an admin" (403) sends the user away. A network
 * blip or a 5xx keeps the operator on the page, which renders degraded.
 */
export function adminAccessOnError(error: unknown): 'redirect' | 'degraded' {
  return error instanceof ApiError && (error.isUnauthorized || error.isForbidden) ? 'redirect' : 'degraded'
}

const FLAG_LABELS: Record<string, string> = {
  'ai.llm.enabled': 'AI model calls',
  'ai.memory.read.enabled': 'Memory reads',
  'ai.cache.semantic.enabled': 'Semantic answer cache',
}

/** "ai.agent.bill_tariff.enabled" -> "Agent: bill tariff"; known flags get a fixed label. */
export function flagLabel(flag: string): string {
  const known = FLAG_LABELS[flag]
  if (known) return known
  const agent = /^ai\.agent\.(.+)\.enabled$/.exec(flag)?.[1]
  return agent ? `Agent: ${agent.replaceAll('_', ' ')}` : flag
}

/** A settings value for display: scalars as text, objects as compact `key: value` pairs, never cut mid-way. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  if (typeof value === 'number') return value.toLocaleString('en-IN')
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(formatValue).join(', ')
  return Object.entries(value as Record<string, unknown>)
    .map(([key, inner]) => `${key.replaceAll('_', ' ')}: ${formatValue(inner)}`)
    .join(' · ')
}

/** "enabled" -> "Enabled"; "daily_tokens" -> "Daily tokens". */
export function humanKey(key: string): string {
  const text = key.replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/**
 * The AI budget card's rows. While plan tiers are hidden a per-tier limit (`{ free, plus }`, from a backend that still
 * has tiers on) is shown as the one limit everyone gets, so no plan name reaches the page.
 */
export function budgetEntries(
  budget: Record<string, unknown>,
  tiersEnabled: boolean = PLAN_TIERS_ENABLED,
): [string, unknown][] {
  return Object.entries(budget).map(([key, value]) => {
    if (tiersEnabled || value === null || typeof value !== 'object' || !('free' in value)) return [key, value]
    return [key, (value as Record<string, unknown>).free]
  })
}
