import { request } from '../http'

/**
 * Real inverter connectors (SolarEdge, Fronius, a generic webhook, ...). Until a home connects one, its live data comes
 * from the simulator ("demo data"). Credentials only ever travel in a request BODY: never in a URL, a query key, a
 * log line or browser storage.
 */

export type ProviderField = {
  /** Key in `credentials`, e.g. "api_key", "site_id". */
  name: string
  label: string
  /** Rendered as a password input. */
  secret: boolean
  help: string | null
  /** False for optional fields (e.g. a Growatt plant id when the token sees one plant). Absent on older APIs = required. */
  required?: boolean
}

export type ConnectorProvider = {
  provider: string
  label: string
  fields: ProviderField[]
  min_poll_interval_s: number
  supports_polling: boolean
  /** False for providers that are listed but not supported yet (shown disabled, with `note`). */
  available: boolean
  note: string | null
}

export type ProvidersResponse = { providers: ConnectorProvider[] }

/** What the connected inverter reports; anything false is shown as "not reported". */
export type ConnectorCapabilities = {
  solar: boolean
  load: boolean
  grid: boolean
  battery_power: boolean
  battery_soc: boolean
  battery_soh: boolean
  lifetime_counters: boolean
  grid_voltage: boolean
}

export type ConnectionStatus = 'not_connected' | 'active' | 'error' | 'auth_failed' | 'paused'

export type SolarConnection = {
  /** "simulator" with status "not_connected" means the home shows demo data. */
  provider: string
  status: ConnectionStatus
  capabilities: ConnectorCapabilities | null
  last_success_at: string | null
  last_error: string | null
  poll_interval_s: number | null
  label: string
}

/** Returned by a save: a webhook connection carries its push URL ONCE (it embeds a secret token). */
export type SavedConnection = SolarConnection & { webhook_url?: string }

export type ConnectionRequest = { provider: string; credentials: Record<string, string> }

export type ConnectionSample = {
  solar_power_kw: number
  home_load_power_kw: number
  grid_import_power_kw: number
  grid_export_power_kw: number
  battery_soc_percent: number | null
}

export type ConnectionTestResult = {
  ok: boolean
  capabilities: ConnectorCapabilities | null
  sample: ConnectionSample | null
  error: string | null
}

const scope = (householdId?: string | null) => (householdId ? { household_id: householdId } : undefined)

export const connectorsApi = {
  providers: (householdId?: string | null) =>
    request<ProvidersResponse>('/energy/connectors/providers', { query: scope(householdId) }),
  connection: (householdId?: string | null) =>
    request<SolarConnection>('/energy/me/connection', { query: scope(householdId) }),
  test: (body: ConnectionRequest, householdId?: string | null) =>
    request<ConnectionTestResult>('/energy/me/connection/test', {
      method: 'POST',
      body,
      query: scope(householdId),
    }),
  save: (body: ConnectionRequest, householdId?: string | null) =>
    request<SavedConnection>('/energy/me/connection', { method: 'PUT', body, query: scope(householdId) }),
  disconnect: (householdId?: string | null) =>
    request<void>('/energy/me/connection', { method: 'DELETE', query: scope(householdId) }),
}
