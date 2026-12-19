import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { qk } from '@/api/queryKeys'
import { mcpApi } from './mcp'

type Call = { url: URL; init: RequestInit }
let calls: Call[]

beforeEach(() => {
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit) => {
      calls.push({ url: new URL(input, 'http://volta.test'), init })
      return new Response('{}', { status: 200, headers: { 'content-type': 'application/json' } })
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

const last = () => calls.at(-1)!
const body = () => JSON.parse(String(last().init.body)) as unknown

describe('mcpApi consent', () => {
  it('reads a sign-in request by id, escaping the id', async () => {
    await mcpApi.consentRequest('r/1')
    expect(last().url.pathname).toBe('/api/integrations/mcp/oauth/requests/r%2F1')
    expect(last().init.method).toBe('GET')
  })

  it('approves with exactly the chosen home and scopes', async () => {
    await mcpApi.approve('r1', { household_id: 'home_b', scopes: ['energy:read'] })
    expect(last().url.pathname).toBe('/api/integrations/mcp/oauth/requests/r1/approve')
    expect(last().init.method).toBe('POST')
    expect(body()).toEqual({ household_id: 'home_b', scopes: ['energy:read'] })
  })

  it('denies without a body', async () => {
    await mcpApi.deny('r1')
    expect(last().url.pathname).toBe('/api/integrations/mcp/oauth/requests/r1/deny')
    expect(last().init.method).toBe('POST')
    expect(last().init.body).toBeUndefined()
  })
})

describe('mcpApi connections and activity', () => {
  it('reads the connection info without a home', async () => {
    await mcpApi.info()
    expect(last().url.pathname).toBe('/api/integrations/mcp/info')
    expect(last().url.search).toBe('')
  })

  it('disconnects one grant with DELETE', async () => {
    await mcpApi.disconnect('g1')
    expect(last().url.pathname).toBe('/api/integrations/mcp/connections/g1')
    expect(last().init.method).toBe('DELETE')
  })

  it('asks for one home’s last 50 calls, or every home when no home is given', async () => {
    await mcpApi.activity({ limit: 50, householdId: 'home_b' })
    expect(Object.fromEntries(last().url.searchParams)).toEqual({ limit: '50', household_id: 'home_b' })
    await mcpApi.activity({ limit: 50, householdId: null })
    expect(Object.fromEntries(last().url.searchParams)).toEqual({ limit: '50' })
  })
})

describe('mcpApi developer tokens', () => {
  it('creates and revokes tokens with the documented bodies', async () => {
    await mcpApi.createToken({
      client_name: 'cli',
      household_id: 'h',
      scopes: ['energy:read'],
      ttl_minutes: 60,
    })
    expect(last().url.pathname).toBe('/api/integrations/mcp/tokens')
    expect(body()).toEqual({
      client_name: 'cli',
      household_id: 'h',
      scopes: ['energy:read'],
      ttl_minutes: 60,
    })
    await mcpApi.revokeToken('tok')
    expect(last().url.pathname).toBe('/api/integrations/mcp/tokens/revoke')
    expect(body()).toEqual({ token: 'tok' })
  })
})

describe('mcp query keys', () => {
  it('puts connections and every activity filter under the prefix a disconnect invalidates', () => {
    for (const key of [
      qk.mcp.connections,
      qk.mcp.activity('h'),
      qk.mcp.activity(null),
      qk.mcp.consent('r1'),
    ]) {
      expect(key[0]).toBe(qk.mcp.all[0])
    }
    expect(qk.mcp.activity('h')).not.toEqual(qk.mcp.activity(null))
  })
})
