import type {
  ConnectionRequest,
  ConnectionStatus,
  ConnectorCapabilities,
  ConnectorProvider,
  SolarConnection,
} from '@/api/endpoints/connectors'
import { isDemoSource } from '@/features/energy/reported'
import { parseServerTime, relativeAge } from '@/lib/dates'

/**
 * Pure rules for Settings → Solar system connection and the "Demo data / Live from ..." chip. Unit tested in
 * view.test.ts. Nothing here stores credentials: they pass through `connectionRequest` straight into a request body.
 */

export const CONNECTION_PATH = '/app/settings/connection'

// --- provider choice ------------------------------------------------------------------------------------------------

const squash = (value: string) => value.toLowerCase().replace(/[^a-z0-9]/g, '')

/**
 * The provider matching the inverter brand chosen in onboarding ("SolarEdge", "Huawei FusionSolar", ...), or null
 * ("Other", unknown brands). An unavailable provider is still returned, so its note is shown.
 */
export function providerForBrand(
  brand: string | null | undefined,
  providers: readonly ConnectorProvider[],
): ConnectorProvider | null {
  const wanted = squash(brand ?? '')
  if (!wanted || wanted === 'other') return null
  return (
    providers.find((p) => {
      const id = squash(p.provider)
      const label = squash(p.label)
      return (
        id === wanted ||
        label === wanted ||
        wanted.startsWith(id) ||
        wanted.startsWith(label) ||
        label.startsWith(wanted)
      )
    }) ?? null
  )
}

/** Only the chosen provider's fields, trimmed; secrets are never logged or kept beyond this call's result. */
export function connectionRequest(
  provider: ConnectorProvider,
  values: Readonly<Record<string, string>>,
): { ok: true; body: ConnectionRequest } | { ok: false; missing: string[] } {
  const credentials: Record<string, string> = {}
  const missing: string[] = []
  for (const field of provider.fields) {
    const value = (values[field.name] ?? '').trim()
    if (value) credentials[field.name] = value
    else if (field.required !== false) missing.push(field.label)
  }
  if (missing.length) return { ok: false, missing }
  return { ok: true, body: { provider: provider.provider, credentials } }
}

// --- capabilities ---------------------------------------------------------------------------------------------------

const CAPABILITY_LABEL: Record<keyof ConnectorCapabilities, string> = {
  solar: 'Solar',
  load: 'Home use',
  grid: 'Grid',
  battery_power: 'Battery power',
  battery_soc: 'Battery level',
  battery_soh: 'Battery health',
  lifetime_counters: 'Lifetime totals',
  grid_voltage: 'Grid voltage',
}

/**
 * Power values the connector works out when the inverter leaves one out (solar + import + discharge = load + export +
 * charge): such a value is still shown, as an estimate. Everything else the inverter does not report stays empty.
 */
const DERIVABLE: ReadonlySet<keyof ConnectorCapabilities> = new Set(['load', 'grid', 'battery_power'])

/** reported: read from the inverter; estimated: worked out from its other readings; missing: left empty. */
export type CapabilityStatus = 'reported' | 'estimated' | 'missing'

export type CapabilityRow = {
  key: keyof ConnectorCapabilities
  label: string
  reported: boolean
  status: CapabilityStatus
}

export const CAPABILITY_NOTE: Record<Exclude<CapabilityStatus, 'reported'>, string> = {
  estimated: 'estimated from your other readings',
  missing: 'not reported',
}

/** "Solar ✓ Home use ≈ estimated Battery level ✗ not reported": one row per capability, in a fixed order. */
export function capabilityRows(capabilities: ConnectorCapabilities | null | undefined): CapabilityRow[] {
  if (!capabilities) return []
  return (Object.keys(CAPABILITY_LABEL) as (keyof ConnectorCapabilities)[]).map((key) => {
    const reported = capabilities[key] === true
    return {
      key,
      label: CAPABILITY_LABEL[key],
      reported,
      status: reported ? 'reported' : DERIVABLE.has(key) ? 'estimated' : 'missing',
    }
  })
}

/**
 * The heading of a successful "Test connection". Only claim to list what the inverter reports when the test returned
 * capabilities: a webhook has no data until the device's first push.
 */
export function testSuccessText(provider: string | null | undefined, capabilities: unknown): string {
  if (capabilities) return 'Connected. Here is what your inverter reports'
  if (provider === 'webhook')
    return 'Ready. Save to get your private webhook address; what your device reports appears here after its first reading.'
  return 'Connected. What your inverter reports appears here after its first reading.'
}

// --- status ---------------------------------------------------------------------------------------------------------

/** Demo data: no inverter connected yet (the simulator), or the connection was removed. */
export const isDemoConnection = (
  connection: Pick<SolarConnection, 'provider' | 'status'> | null | undefined,
) => !connection || connection.status === 'not_connected' || isDemoSource(connection.provider)

/** The connection stopped delivering and needs the owner (new credentials or a retry). */
export const needsReconnect = (status: ConnectionStatus | null | undefined) =>
  status === 'error' || status === 'auth_failed'

export type StatusView = { tone: 'green' | 'orange' | 'red' | 'neutral'; label: string }

export const STATUS_VIEW: Record<ConnectionStatus, StatusView> = {
  not_connected: { tone: 'neutral', label: 'Not connected · demo data' },
  active: { tone: 'green', label: 'Connected' },
  error: { tone: 'red', label: 'Connection error' },
  auth_failed: { tone: 'red', label: 'Sign-in rejected' },
  paused: { tone: 'orange', label: 'Paused' },
}

/** Why the owner must act, in words, for the dashboard alert. */
export function reconnectMessage(connection: Pick<SolarConnection, 'status' | 'label'>): string | null {
  if (connection.status === 'auth_failed')
    return `${connection.label} rejected Volta’s sign-in. Update your credentials to keep live data flowing.`
  if (connection.status === 'error')
    return `Volta can’t read from ${connection.label} right now, so these figures may be old.`
  return null
}

/** "12 min ago", or null for a missing / unparseable time. */
export function updatedAgo(iso: string | null | undefined, nowMs: number): string | null {
  if (!iso) return null
  const at = parseServerTime(iso)
  return Number.isFinite(at) ? relativeAge(at, nowMs) : null
}

// --- data-source chip -----------------------------------------------------------------------------------------------

export type SourceChip = { kind: 'demo' } | { kind: 'live'; text: string }

/**
 * "Demo data" for the simulator; otherwise "Live from SolarEdge · updated 2 min ago". The live reading names the
 * source; the connection (when loaded) gives the friendly label.
 */
export function sourceChip(
  live: { data_source: string; timestamp: string } | null | undefined,
  connection: Pick<SolarConnection, 'label' | 'provider'> | null | undefined,
  nowMs: number,
): SourceChip | null {
  if (!live) return null
  if (isDemoSource(live.data_source)) return { kind: 'demo' }
  const label =
    connection && !isDemoSource(connection.provider) && connection.label
      ? connection.label
      : prettySource(live.data_source)
  const ago = updatedAgo(live.timestamp, nowMs)
  return { kind: 'live', text: ago ? `Live from ${label} · updated ${ago}` : `Live from ${label}` }
}

const KNOWN_SOURCES: Record<string, string> = {
  solaredge: 'SolarEdge',
  fronius: 'Fronius',
  webhook: 'your webhook',
}

const prettySource = (source: string) =>
  KNOWN_SOURCES[source.toLowerCase()] ?? source.charAt(0).toUpperCase() + source.slice(1)
