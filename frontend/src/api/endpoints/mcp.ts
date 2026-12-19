import { request } from '../http'

/**
 * "Sign in to Volta" for AI apps over MCP (docs/multi-agent/23-mcp-server.md). Volta is the OAuth authorization
 * server: the AI app sends the browser to the backend's /authorize, which hands over to the consent page with a
 * request id. Every call here needs the user's own login, never an MCP token.
 */

export type McpScope = 'energy:read' | 'knowledge:read' | 'actions:propose'

export const MCP_SCOPES: readonly McpScope[] = ['energy:read', 'knowledge:read', 'actions:propose']

export type ConsentClient = {
  client_id: string
  /** Chosen by the app itself during registration: untrusted text, always rendered as plain text. */
  client_name: string
  client_uri: string | null
  /** Where the browser goes after the decision, e.g. "claude.ai" or "127.0.0.1:33418". */
  redirect_host: string
  /** No app is verified yet; the consent page always says "Unverified app". */
  verified: boolean
}

export type ConsentScope = {
  scope: string
  label: string
  description: string
  default_selected: boolean
  /** Can lead to a device switching (after the user confirms it in Volta). */
  sensitive: boolean
}

export type ConsentHome = {
  household_id: string
  label: string
  system_type: string
  location: string | null
  is_primary: boolean
}

export type ConsentRequest = {
  request_id: string
  client: ConsentClient
  requested_scopes: string[]
  scopes: ConsentScope[]
  homes: ConsentHome[]
  expires_at: string
}

export type ConsentApproval = { household_id: string; scopes: string[] }

/** Where to send the browser next: the AI app's redirect URI with a code (approve) or an error (deny). */
export type ConsentDecision = { redirect_to: string }

export type McpConnection = {
  grant_id: string
  client_id: string
  client_name: string
  household_id: string
  home_label: string
  scopes: string[]
  created_at: string
  last_used_at: string | null
  expires_at: string
}

export type McpCallOutcome = 'ok' | 'tool_error' | 'denied' | 'rate_limited' | 'blocked' | 'warned' | 'error'

export type McpActivity = {
  id: string
  created_at: string
  client_id: string
  client_name: string | null
  tool: string
  outcome: McpCallOutcome
  error_code: string | null
  duration_ms: number
  household_id: string
}

export type ActivityParams = {
  /** 1..50; the settings page asks for the last 50. */
  limit?: number
  /** Only this home's calls; omit (or null) for every home. */
  householdId?: string | null
}

export type DeveloperTokenRequest = {
  client_name: string
  household_id?: string | null
  scopes?: McpScope[]
  /** At most `MAX_TOKEN_TTL_MINUTES`. */
  ttl_minutes?: number
}

export type DeveloperToken = {
  access_token: string
  token_type: string
  token_id: string
  expires_at: string
  scopes: string[]
  household_id: string
  client_id: string
  mcp_url: string
}

/** The backend's public MCP address and sign-in method (the browser only knows the relative `/api` proxy). */
export type McpConnectionInfo = { mcp_url: string; oauth_enabled: boolean; scopes: string[] }

export const MAX_TOKEN_TTL_MINUTES = 1440

const consentPath = (requestId: string) => `/integrations/mcp/oauth/requests/${encodeURIComponent(requestId)}`

export const mcpApi = {
  consentRequest: (requestId: string) => request<ConsentRequest>(consentPath(requestId)),
  approve: (requestId: string, body: ConsentApproval) =>
    request<ConsentDecision>(`${consentPath(requestId)}/approve`, { method: 'POST', body }),
  deny: (requestId: string) => request<ConsentDecision>(`${consentPath(requestId)}/deny`, { method: 'POST' }),

  info: () => request<McpConnectionInfo>('/integrations/mcp/info'),
  connections: () => request<McpConnection[]>('/integrations/mcp/connections'),
  disconnect: (grantId: string) =>
    request<void>(`/integrations/mcp/connections/${encodeURIComponent(grantId)}`, { method: 'DELETE' }),

  activity: ({ limit, householdId }: ActivityParams = {}) =>
    request<McpActivity[]>('/integrations/mcp/activity', { query: { limit, household_id: householdId } }),

  createToken: (body: DeveloperTokenRequest) =>
    request<DeveloperToken>('/integrations/mcp/tokens', { method: 'POST', body }),
  revokeToken: (token: string) =>
    request<void>('/integrations/mcp/tokens/revoke', { method: 'POST', body: { token } }),
}
