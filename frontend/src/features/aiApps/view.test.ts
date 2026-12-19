import { describe, expect, it } from 'vitest'
import type { ConsentHome, ConsentScope } from '@/api/endpoints/mcp'
import { ApiError } from '@/api/errors'
import {
  acceptRedirect,
  activityHousehold,
  canApprove,
  claudeCodeCommand,
  claudeCodeTokenCommand,
  consentProblem,
  defaultHomeId,
  formatCountdown,
  homeDetail,
  initialScopeSelection,
  lastUsedLabel,
  msUntil,
  outcomeBadge,
  resolveMcpUrl,
  shouldRetryConsent,
  toggleScope,
  tokenRequest,
  toolLabel,
  visibleScopes,
} from './view'

const scope = (s: string, default_selected: boolean, sensitive = false): ConsentScope => ({
  scope: s,
  label: s,
  description: '',
  default_selected,
  sensitive,
})
const SCOPES = [
  scope('energy:read', true),
  scope('knowledge:read', true),
  scope('actions:propose', false, true),
]

const home = (id: string, is_primary: boolean): ConsentHome => ({
  household_id: id,
  label: id,
  system_type: 'hybrid',
  location: 'Pune',
  is_primary,
})

describe('toolLabel', () => {
  it('describes tools in plain words and falls back to the raw name', () => {
    expect(toolLabel('get_live_energy_state')).toBe('Read live energy')
    expect(toolLabel('propose_device_action')).toBe('Asked to switch a device')
    expect(toolLabel('search_knowledge')).toBe('Searched your documents')
    expect(toolLabel('brand_new_tool')).toBe('brand_new_tool')
  })
})

describe('outcomeBadge', () => {
  it('maps each outcome to homeowner wording', () => {
    expect(outcomeBadge('ok')).toEqual({ label: 'Done', tone: 'green' })
    expect(outcomeBadge('denied').label).toBe('Not allowed')
    expect(outcomeBadge('blocked').label).toBe('Blocked by safety check')
    expect(outcomeBadge('warned').label).toBe('Flagged')
    expect(outcomeBadge('rate_limited').label).toBe('Too many requests')
    expect(outcomeBadge('tool_error').label).toBe('Failed')
    expect(outcomeBadge('error').label).toBe('Failed')
    expect(outcomeBadge('mystery')).toEqual({ label: 'Unknown', tone: 'neutral' })
  })
})

describe('scope selection', () => {
  it('offers only the scopes the app requested, in the server’s order', () => {
    const request = { scopes: SCOPES, requested_scopes: ['actions:propose', 'energy:read'] }
    expect(visibleScopes(request).map((s) => s.scope)).toEqual(['energy:read', 'actions:propose'])
  })

  it('pre-checks default scopes and leaves device actions unchecked', () => {
    const request = { scopes: SCOPES, requested_scopes: SCOPES.map((s) => s.scope) }
    expect(initialScopeSelection(request)).toEqual(['energy:read', 'knowledge:read'])
  })

  it('never pre-checks a default scope the app did not request', () => {
    expect(initialScopeSelection({ scopes: SCOPES, requested_scopes: ['knowledge:read'] })).toEqual([
      'knowledge:read',
    ])
  })

  it('keeps the order stable when toggling', () => {
    const order = ['energy:read', 'knowledge:read', 'actions:propose']
    expect(toggleScope(['knowledge:read'], 'energy:read', true, order)).toEqual([
      'energy:read',
      'knowledge:read',
    ])
    expect(toggleScope(['energy:read', 'knowledge:read'], 'energy:read', false, order)).toEqual([
      'knowledge:read',
    ])
  })

  it('allows approval only with a home, at least one scope, and nothing in flight', () => {
    expect(canApprove('h', ['energy:read'], false)).toBe(true)
    expect(canApprove('h', [], false)).toBe(false)
    expect(canApprove(null, ['energy:read'], false)).toBe(false)
    expect(canApprove('h', ['energy:read'], true)).toBe(false)
  })
})

describe('homes', () => {
  it('pre-selects the primary home, else the first', () => {
    expect(defaultHomeId([home('a', false), home('b', true)])).toBe('b')
    expect(defaultHomeId([home('a', false), home('c', false)])).toBe('a')
    expect(defaultHomeId([])).toBeNull()
  })

  it('describes a home by system and place', () => {
    expect(homeDetail({ system_type: 'on_grid', location: ' Pune ' })).toBe('On grid · Pune')
    expect(homeDetail({ system_type: '', location: null })).toBe('')
  })
})

describe('acceptRedirect', () => {
  it('accepts https, loopback and custom-scheme redirect URIs', () => {
    expect(acceptRedirect('https://claude.ai/api/mcp/auth_callback?code=x')).toBe(
      'https://claude.ai/api/mcp/auth_callback?code=x',
    )
    expect(acceptRedirect('http://127.0.0.1:9/cb?code=x')).toBe('http://127.0.0.1:9/cb?code=x')
    expect(acceptRedirect('cursor://anysphere.cursor-mcp/oauth/callback?code=x')).toBe(
      'cursor://anysphere.cursor-mcp/oauth/callback?code=x',
    )
  })

  it('refuses non-strings, relative paths and script schemes', () => {
    expect(acceptRedirect(undefined)).toBeNull()
    expect(acceptRedirect({ href: 'https://x' })).toBeNull()
    expect(acceptRedirect('')).toBeNull()
    expect(acceptRedirect('/app')).toBeNull()
    expect(acceptRedirect('javascript:alert(1)')).toBeNull()
    expect(acceptRedirect('JavaScript:alert(1)')).toBeNull()
    expect(acceptRedirect('data:text/html,<script>1</script>')).toBeNull()
  })
})

describe('consent errors', () => {
  it('tells expired, answered and network failures apart', () => {
    expect(consentProblem(new ApiError(404, 'not_found', ''))).toBe('expired')
    expect(consentProblem(new ApiError(409, 'conflict', ''))).toBe('answered')
    expect(consentProblem(new ApiError(0, 'network_error', ''))).toBe('network')
    expect(consentProblem(new ApiError(500, 'error', ''))).toBe('unknown')
    expect(consentProblem(new Error('x'))).toBe('unknown')
  })

  it('retries only failures that might pass on a second try', () => {
    expect(shouldRetryConsent(0, new ApiError(404, 'not_found', ''))).toBe(false)
    expect(shouldRetryConsent(0, new ApiError(409, 'conflict', ''))).toBe(false)
    expect(shouldRetryConsent(0, new ApiError(0, 'network_error', ''))).toBe(true)
    expect(shouldRetryConsent(2, new ApiError(0, 'network_error', ''))).toBe(false)
  })
})

describe('time', () => {
  const now = Date.parse('2026-12-19T10:00:00Z')

  it('reads zone-less expiry as UTC and never goes negative', () => {
    expect(msUntil('2026-12-19T10:05:00', now)).toBe(300_000)
    expect(msUntil('2026-12-19T10:05:00+00:00', now)).toBe(300_000)
    expect(msUntil('2026-12-19T09:00:00Z', now)).toBe(0)
    expect(msUntil('not a date', now)).toBe(0)
  })

  it('formats a countdown as m:ss', () => {
    expect(formatCountdown(300_000)).toBe('5:00')
    expect(formatCountdown(61_001)).toBe('1:02')
    expect(formatCountdown(0)).toBe('0:00')
  })

  it('says "Never" for an app that has not made a call', () => {
    expect(lastUsedLabel(null)).toBe('Never')
    expect(lastUsedLabel('2026-12-19T10:00:00')).not.toBe('Never')
  })
})

describe('activityHousehold', () => {
  it('filters by the active home or asks for every home', () => {
    expect(activityHousehold('active', 'home_a')).toBe('home_a')
    expect(activityHousehold('all', 'home_a')).toBeNull()
  })
})

describe('resolveMcpUrl', () => {
  it("prefers the backend's own address over every other source", () => {
    expect(
      resolveMcpUrl({
        fromServer: 'http://localhost:8000/mcp',
        fromToken: 'https://t/mcp',
        configured: 'https://c/mcp',
        apiBase: '/api',
      }),
    ).toBe('http://localhost:8000/mcp')
    expect(resolveMcpUrl({ fromServer: ' ', configured: 'https://c/mcp', apiBase: '/api' })).toBe(
      'https://c/mcp',
    )
  })

  it('prefers the URL the backend returned, then the configured one', () => {
    expect(
      resolveMcpUrl({
        fromToken: 'https://api.volta.test/mcp',
        configured: 'https://x/mcp',
        apiBase: '/api',
      }),
    ).toBe('https://api.volta.test/mcp')
    expect(resolveMcpUrl({ configured: 'https://x/mcp', apiBase: '/api' })).toBe('https://x/mcp')
  })

  it('derives it from an absolute API base, and gives up on a relative proxy path', () => {
    expect(resolveMcpUrl({ apiBase: 'https://api.volta.test/v1' })).toBe('https://api.volta.test/mcp')
    expect(resolveMcpUrl({ apiBase: '/api' })).toBeNull()
    expect(resolveMcpUrl({ configured: '  ', apiBase: '/api' })).toBeNull()
  })
})

describe('snippets', () => {
  it('builds the Claude Code command for OAuth sign-in', () => {
    expect(claudeCodeCommand('https://api.volta.test/mcp')).toBe(
      'claude mcp add --transport http volta https://api.volta.test/mcp',
    )
  })

  it('quotes a URL with shell characters', () => {
    expect(claudeCodeCommand("https://x/mcp?a=1&b='2'")).toBe(
      `claude mcp add --transport http volta 'https://x/mcp?a=1&b='\\''2'\\'''`,
    )
  })

  it('adds the bearer header for a developer token', () => {
    expect(claudeCodeTokenCommand('http://localhost:8000/mcp', 'eyJ.abc.def')).toBe(
      "claude mcp add --transport http volta http://localhost:8000/mcp --header 'Authorization: Bearer eyJ.abc.def'",
    )
  })
})

describe('tokenRequest', () => {
  const form = {
    clientName: ' my-cli ',
    householdId: 'home_a',
    scopes: ['knowledge:read', 'energy:read'],
    ttlMinutes: 60,
  }

  it('builds the POST body with a trimmed name and scopes in canonical order', () => {
    expect(tokenRequest(form)).toEqual({
      ok: true,
      body: {
        client_name: 'my-cli',
        household_id: 'home_a',
        scopes: ['energy:read', 'knowledge:read'],
        ttl_minutes: 60,
      },
    })
  })

  it('leaves the home out when none is active (the server uses the primary)', () => {
    const result = tokenRequest({ ...form, householdId: null })
    expect(result.ok && 'household_id' in result.body).toBe(false)
  })

  it('explains what is missing', () => {
    expect(tokenRequest({ ...form, clientName: '  ' }).ok).toBe(false)
    expect(tokenRequest({ ...form, scopes: [] }).ok).toBe(false)
    expect(tokenRequest({ ...form, scopes: ['admin:all'] }).ok).toBe(false)
    expect(tokenRequest({ ...form, ttlMinutes: 1441 }).ok).toBe(false)
  })
})
