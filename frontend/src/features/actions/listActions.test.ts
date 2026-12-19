import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { assistantApi } from '@/api/endpoints/assistant'
import { qk } from '@/api/queryKeys'

let urls: URL[]

beforeEach(() => {
  urls = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      urls.push(new URL(input, 'http://volta.test'))
      return new Response('[]', { status: 200, headers: { 'content-type': 'application/json' } })
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

describe('assistantApi.listActions', () => {
  it('asks for one home’s confirmable actions', async () => {
    await assistantApi.listActions({ status: 'awaiting_confirmation', limit: 20, householdId: 'home_b' })
    const url = urls[0]!
    expect(url.pathname).toBe('/api/assistant/actions')
    expect(Object.fromEntries(url.searchParams)).toEqual({
      status: 'awaiting_confirmation',
      limit: '20',
      household_id: 'home_b',
    })
  })

  it('leaves out what was not given, so the server returns every status for the primary home', async () => {
    await assistantApi.listActions({ householdId: null })
    await assistantApi.listActions()
    expect(urls.map((u) => u.search)).toEqual(['', ''])
  })

  it('reads one action for the given home', async () => {
    await assistantApi.getAction('p1', 'home_b')
    expect(urls[0]!.pathname).toBe('/api/assistant/actions/p1')
    expect(urls[0]!.searchParams.get('household_id')).toBe('home_b')
  })
})

describe('action query keys', () => {
  it('keys pending and recent by home, under the prefix a decision invalidates', () => {
    expect(qk.actions.pending('home_a')).not.toEqual(qk.actions.pending('home_b'))
    expect(qk.actions.pending('home_a')).not.toEqual(qk.actions.recent('home_a'))
    for (const key of [qk.actions.pending('h'), qk.actions.recent('h'), qk.actions.detail('p1', 'h')]) {
      expect(key.slice(0, 2)).toEqual([...qk.actions.all])
    }
    expect(qk.notifications('h').slice(0, 1)).toEqual([...qk.notificationsAll])
  })
})
