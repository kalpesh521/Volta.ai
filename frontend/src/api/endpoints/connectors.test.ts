import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { qk } from '@/api/queryKeys'
import { connectorsApi } from './connectors'

type Call = { url: URL; init: RequestInit }
let calls: Call[]
let nextResponse: () => Response

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  calls = []
  nextResponse = () => json({})
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit) => {
      calls.push({ url: new URL(input, 'http://volta.test'), init })
      return nextResponse()
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

const last = () => calls.at(-1)!
const HOME = 'home_b2'
const BODY = { provider: 'solaredge', credentials: { site_id: '123', api_key: 'super-secret' } }

describe('connectorsApi', () => {
  it('reads the provider catalogue and the connection for the active home', async () => {
    await connectorsApi.providers(HOME)
    expect(last().url.pathname).toBe('/api/energy/connectors/providers')
    expect(last().url.searchParams.get('household_id')).toBe(HOME)
    await connectorsApi.connection(HOME)
    expect(last().url.pathname).toBe('/api/energy/me/connection')
    expect(last().init.method).toBe('GET')
  })

  it('omits household_id when no home is selected', async () => {
    await connectorsApi.connection(null)
    expect(last().url.search).toBe('')
  })

  it.each([
    ['test', () => connectorsApi.test(BODY, HOME), 'POST', '/api/energy/me/connection/test'],
    ['save', () => connectorsApi.save(BODY, HOME), 'PUT', '/api/energy/me/connection'],
  ] as const)(
    '%s sends credentials only in the JSON body, never in the URL',
    async (_, call, method, path) => {
      await call()
      expect(last().init.method).toBe(method)
      expect(last().url.pathname).toBe(path)
      expect(Object.fromEntries(last().url.searchParams)).toEqual({ household_id: HOME })
      expect(last().url.href).not.toContain('super-secret')
      expect(JSON.parse(String(last().init.body))).toEqual(BODY)
    },
  )

  it('disconnects with DELETE and accepts an empty 204', async () => {
    nextResponse = () => new Response(null, { status: 204 })
    await expect(connectorsApi.disconnect(HOME)).resolves.toBeUndefined()
    expect(last().init.method).toBe('DELETE')
    expect(last().url.pathname).toBe('/api/energy/me/connection')
  })

  it('returns the one-time webhook URL from a save', async () => {
    nextResponse = () =>
      json({ provider: 'webhook', status: 'active', webhook_url: 'https://volta.test/hook/abc' })
    const saved = await connectorsApi.save({ provider: 'webhook', credentials: {} }, HOME)
    expect(saved.webhook_url).toBe('https://volta.test/hook/abc')
  })

  it('surfaces a failed save (400) as an ApiError with the server message', async () => {
    nextResponse = () =>
      json({ success: false, error: { code: 'connection_test_failed', message: 'Invalid API key' } }, 400)
    await expect(connectorsApi.save(BODY, HOME)).rejects.toMatchObject({
      status: 400,
      code: 'connection_test_failed',
      message: 'Invalid API key',
    })
  })
})

describe('connection query keys', () => {
  it('keeps the connection under the home’s energy prefix and holds no credentials', () => {
    expect(qk.energy.connection(HOME).slice(0, 2)).toEqual(qk.energy.all(HOME))
    expect(qk.energy.connection(HOME)).not.toEqual(qk.energy.connection('other'))
    expect(JSON.stringify([qk.energy.connection(HOME), qk.connectors.providers(HOME)])).not.toContain(
      'secret',
    )
  })
})
