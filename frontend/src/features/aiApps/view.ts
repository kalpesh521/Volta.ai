/**
 * Pure view helpers for "Sign in to Volta" (the OAuth consent page) and Settings → AI apps.
 * No React, no I/O: everything here is unit-tested in view.test.ts.
 */
import type {
  ConsentHome,
  ConsentRequest,
  ConsentScope,
  DeveloperTokenRequest,
  McpCallOutcome,
  McpScope,
} from '@/api/endpoints/mcp'
import { MAX_TOKEN_TTL_MINUTES, MCP_SCOPES } from '@/api/endpoints/mcp'
import { ApiError } from '@/api/errors'
import type { BadgeTone } from '@/components/app/Badge'
import { parseServerTime } from '@/lib/dates'

// ---------------------------------------------------------------------------------------------------------------
// Tools and outcomes (activity list)
// ---------------------------------------------------------------------------------------------------------------

/** Plain words for the MCP tools (backend app/mcp_server/tools). Unknown tools fall back to their raw name. */
const TOOL_LABELS: Record<string, string> = {
  get_live_energy_state: 'Read live energy',
  get_battery_status: 'Read battery status',
  get_grid_status: 'Read grid status',
  get_device_readings: 'Read device readings',
  get_weather_data: 'Read the weather',
  get_daily_energy_summary: 'Read daily energy summary',
  get_hourly_energy_summary: 'Read hourly energy summary',
  get_recent_trend: 'Read recent trend',
  get_household_profile: 'Read home profile',
  search_knowledge: 'Searched your documents',
  propose_device_action: 'Asked to switch a device',
}

export function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? tool
}

const OUTCOME_BADGES: Record<McpCallOutcome, { label: string; tone: BadgeTone }> = {
  ok: { label: 'Done', tone: 'green' },
  denied: { label: 'Not allowed', tone: 'red' },
  blocked: { label: 'Blocked by safety check', tone: 'red' },
  warned: { label: 'Flagged', tone: 'yellow' },
  rate_limited: { label: 'Too many requests', tone: 'orange' },
  tool_error: { label: 'Failed', tone: 'red' },
  error: { label: 'Failed', tone: 'red' },
}

export function outcomeBadge(outcome: string): { label: string; tone: BadgeTone } {
  return OUTCOME_BADGES[outcome as McpCallOutcome] ?? { label: 'Unknown', tone: 'neutral' }
}

// ---------------------------------------------------------------------------------------------------------------
// Scopes
// ---------------------------------------------------------------------------------------------------------------

/** Short chip labels for granted scopes (the consent page uses the server's own labels instead). */
const SCOPE_LABELS: Record<McpScope, string> = {
  'energy:read': 'Read energy data',
  'knowledge:read': 'Search documents',
  'actions:propose': 'Ask to switch devices',
}

export function scopeLabel(scope: string): string {
  return SCOPE_LABELS[scope as McpScope] ?? scope
}

export function isSensitiveScope(scope: string): boolean {
  return scope === 'actions:propose'
}

/** The permissions the app asked for, in the server's order. Scopes the app did not request are never offered. */
export function visibleScopes(request: Pick<ConsentRequest, 'scopes' | 'requested_scopes'>): ConsentScope[] {
  const requested = new Set(request.requested_scopes)
  return request.scopes.filter((scope) => requested.has(scope.scope))
}

/** Pre-checked permissions: the visible ones the server marks `default_selected` (never `actions:propose` by default). */
export function initialScopeSelection(
  request: Pick<ConsentRequest, 'scopes' | 'requested_scopes'>,
): string[] {
  return visibleScopes(request)
    .filter((scope) => scope.default_selected)
    .map((scope) => scope.scope)
}

/** Toggle one scope, keeping the server's order so the request body is stable. */
export function toggleScope(
  selected: readonly string[],
  scope: string,
  on: boolean,
  order: readonly string[],
): string[] {
  const next = new Set(selected)
  if (on) next.add(scope)
  else next.delete(scope)
  return order.filter((s) => next.has(s))
}

// ---------------------------------------------------------------------------------------------------------------
// Homes
// ---------------------------------------------------------------------------------------------------------------

/** The home pre-selected on the consent page: the primary home, else the first one. */
export function defaultHomeId(homes: readonly ConsentHome[]): string | null {
  return (homes.find((home) => home.is_primary) ?? homes[0])?.household_id ?? null
}

/** "Hybrid · Pune" from the system type and location; either may be missing. */
export function homeDetail(home: Pick<ConsentHome, 'system_type' | 'location'>): string {
  const system = home.system_type ? home.system_type.replaceAll('_', ' ') : ''
  const type = system ? system[0]!.toUpperCase() + system.slice(1) : ''
  return [type, home.location?.trim()].filter(Boolean).join(' · ')
}

// ---------------------------------------------------------------------------------------------------------------
// The consent decision
// ---------------------------------------------------------------------------------------------------------------

export function canApprove(householdId: string | null, scopes: readonly string[], busy: boolean): boolean {
  return !busy && !!householdId && scopes.length > 0
}

/** Schemes that run code in the page if assigned to `location`; a redirect never uses them. */
const SCRIPT_SCHEMES = new Set(['javascript:', 'data:', 'vbscript:', 'blob:', 'file:'])

/**
 * The browser is sent to whatever redirect URI the AI app registered, which can be https, a loopback
 * `http://127.0.0.1:port/…` or a custom scheme such as `cursor://…`. Only an absolute URL string with a
 * non-script scheme is accepted; anything else returns null and the page shows an error instead.
 */
export function acceptRedirect(value: unknown): string | null {
  if (typeof value !== 'string' || !value.trim()) return null
  let url: URL
  try {
    url = new URL(value)
  } catch {
    return null
  }
  return SCRIPT_SCHEMES.has(url.protocol.toLowerCase()) ? null : value
}

export type ConsentProblem = 'expired' | 'answered' | 'network' | 'unknown'

/** 404: unknown or expired; 409: already approved or denied; status 0: Volta could not be reached. */
export function consentProblem(error: unknown): ConsentProblem {
  if (!(error instanceof ApiError)) return 'unknown'
  if (error.status === 404) return 'expired'
  if (error.status === 409) return 'answered'
  if (error.isNetwork) return 'network'
  return 'unknown'
}

/** Only transient failures are retried automatically; a 404/409 will not change by asking again. */
export function shouldRetryConsent(failureCount: number, error: unknown): boolean {
  const problem = consentProblem(error)
  return (problem === 'network' || problem === 'unknown') && failureCount < 2
}

// ---------------------------------------------------------------------------------------------------------------
// Time
// ---------------------------------------------------------------------------------------------------------------

/** Milliseconds until `expiresAt`, never negative; 0 when it cannot be read. */
export function msUntil(expiresAt: string, now: number): number {
  const deadline = parseServerTime(expiresAt)
  return Number.isFinite(deadline) ? Math.max(0, deadline - now) : 0
}

/** "4:05" for a countdown; hours are folded into minutes ("72:00"). */
export function formatCountdown(ms: number): string {
  const total = Math.ceil(Math.max(0, ms) / 1000)
  const minutes = Math.floor(total / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return `${minutes}:${seconds}`
}

/** Show the countdown as urgent in the last minute. */
export const EXPIRY_WARNING_MS = 60_000

const dateTimeFormat = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})
const dateFormat = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

/** "19 Dec, 14:05" in the browser's zone; empty when the value cannot be read. */
export function formatDateTime(iso: string): string {
  const ms = parseServerTime(iso)
  return Number.isFinite(ms) ? dateTimeFormat.format(ms) : ''
}

/** "19 Dec 2026" in the browser's zone; empty when the value cannot be read. */
export function formatDate(iso: string): string {
  const ms = parseServerTime(iso)
  return Number.isFinite(ms) ? dateFormat.format(ms) : ''
}

export function lastUsedLabel(lastUsedAt: string | null): string {
  return lastUsedAt ? formatDateTime(lastUsedAt) || 'Unknown' : 'Never'
}

// ---------------------------------------------------------------------------------------------------------------
// Activity filter
// ---------------------------------------------------------------------------------------------------------------

export type ActivityScope = 'active' | 'all'

export const ACTIVITY_LIMIT = 50

/** The `household_id` to ask for: the active home, or none for every home. */
export function activityHousehold(scope: ActivityScope, activeHouseholdId: string | null): string | null {
  return scope === 'active' ? activeHouseholdId : null
}

// ---------------------------------------------------------------------------------------------------------------
// Connecting: MCP URL and snippets
// ---------------------------------------------------------------------------------------------------------------

/**
 * The MCP endpoint to show, most reliable first: the URL the backend returned with a developer token, a configured
 * `VITE_MCP_URL`, or `<API origin>/mcp` when the API base is an absolute URL. With the default relative `/api` base
 * (a dev proxy) the browser cannot know the backend's public address, so this returns null.
 */
export function resolveMcpUrl(sources: {
  /** From `GET /integrations/mcp/info`: the backend's own MCP_PUBLIC_URL, the authoritative answer. */
  fromServer?: string | null
  fromToken?: string | null
  configured?: string | null
  apiBase: string
}): string | null {
  const direct = sources.fromServer?.trim() || sources.fromToken?.trim() || sources.configured?.trim()
  if (direct) return direct
  try {
    return `${new URL(sources.apiBase).origin}/mcp`
  } catch {
    return null
  }
}

/** POSIX-shell quoting: plain URLs pass through, anything else is single-quoted. */
export function shellQuote(value: string): string {
  return /^[\w@%+=:,./-]+$/.test(value) ? value : `'${value.replaceAll("'", `'\\''`)}'`
}

export const MCP_SERVER_NAME = 'volta'

/** Claude Code with OAuth: it opens "Sign in to Volta" in the browser on first use. */
export function claudeCodeCommand(mcpUrl: string): string {
  return `claude mcp add --transport http ${MCP_SERVER_NAME} ${shellQuote(mcpUrl)}`
}

/** Claude Code with a developer token passed as a header (no browser sign-in). */
export function claudeCodeTokenCommand(mcpUrl: string, accessToken: string): string {
  return `${claudeCodeCommand(mcpUrl)} --header ${shellQuote(`Authorization: Bearer ${accessToken}`)}`
}

// ---------------------------------------------------------------------------------------------------------------
// Developer tokens
// ---------------------------------------------------------------------------------------------------------------

export const TOKEN_LIFETIMES = [
  { minutes: 15, label: '15 minutes' },
  { minutes: 60, label: '1 hour' },
  { minutes: 480, label: '8 hours' },
  { minutes: 1440, label: '24 hours' },
] as const satisfies readonly { minutes: number; label: string }[]

export const DEFAULT_TOKEN_LIFETIME = 60

/** Read-only by default, as on the server; `actions:propose` must be ticked on purpose. */
export const DEFAULT_TOKEN_SCOPES: readonly McpScope[] = ['energy:read', 'knowledge:read']

export type TokenForm = {
  clientName: string
  householdId: string | null
  scopes: readonly string[]
  ttlMinutes: number
}

export type TokenFormResult = { ok: true; body: DeveloperTokenRequest } | { ok: false; error: string }

const CLIENT_NAME_MAX = 64

/** Validate the form and build the POST body, or say what to fix. */
export function tokenRequest(form: TokenForm): TokenFormResult {
  const name = form.clientName.trim()
  if (!name) return { ok: false, error: 'Give the token a name, e.g. the app that will use it.' }
  if (name.length > CLIENT_NAME_MAX)
    return { ok: false, error: `Keep the name under ${CLIENT_NAME_MAX} characters.` }
  const scopes = MCP_SCOPES.filter((scope) => form.scopes.includes(scope))
  if (!scopes.length) return { ok: false, error: 'Choose at least one permission.' }
  if (!Number.isInteger(form.ttlMinutes) || form.ttlMinutes < 1 || form.ttlMinutes > MAX_TOKEN_TTL_MINUTES)
    return { ok: false, error: 'Choose how long the token should last.' }
  return {
    ok: true,
    body: {
      client_name: name,
      ...(form.householdId ? { household_id: form.householdId } : {}),
      scopes,
      ttl_minutes: form.ttlMinutes,
    },
  }
}
