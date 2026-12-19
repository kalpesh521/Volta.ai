import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeXhr } from '../fakeXhr.testutil'
import { assistantApi } from './assistant'
import { automationsApi, type Rule } from './automations'
import { connectorsApi } from './connectors'
import { knowledgeApi } from './knowledge'
import { notificationsApi } from './notifications'
import { recommendationsApi } from './recommendations'

/** Every per-home call must name the active home, or the server silently answers for the primary home. */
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

const HOME = 'home_b2'
const rule = { id: 'r1' } as unknown as Rule

const perHomeCalls: [string, () => Promise<unknown>][] = [
  ['recommendations list', () => recommendationsApi.list(HOME)],
  ['recommendation seen', () => recommendationsApi.mark('r1', 'seen', HOME)],
  ['recommendation dismiss', () => recommendationsApi.mark('r1', 'dismiss', HOME)],
  ['recommendation acted', () => recommendationsApi.mark('r1', 'acted', HOME)],
  ['notifications list', () => notificationsApi.list(HOME)],
  ['notifications scan', () => notificationsApi.scan(HOME)],
  ['notification read', () => notificationsApi.markRead('n1', HOME)],
  ['automations list', () => automationsApi.list(HOME)],
  ['automation create', () => automationsApi.create(rule, HOME)],
  ['automation approve', () => automationsApi.approve('a1', 'fp', HOME)],
  ['automation pause', () => automationsApi.transition('a1', 'pause', HOME)],
  ['automation resume', () => automationsApi.transition('a1', 'resume', HOME)],
  ['automation delete', () => automationsApi.remove('a1', HOME)],
  ['action confirm', () => assistantApi.confirmAction('p1', true, HOME)],
  ['action reject', () => assistantApi.rejectAction('p1', HOME)],
  ['actions list', () => assistantApi.listActions({ status: 'awaiting_confirmation', householdId: HOME })],
  ['action read', () => assistantApi.getAction('p1', HOME)],
  ['memory list', () => assistantApi.memory(HOME)],
  ['conversations of a home', () => assistantApi.conversationsForHome(HOME)],
  ['documents list', () => knowledgeApi.list(HOME)],
  ['inverter connection', () => connectorsApi.connection(HOME)],
  ['inverter connection test', () => connectorsApi.test({ provider: 'fronius', credentials: {} }, HOME)],
  ['inverter connection save', () => connectorsApi.save({ provider: 'fronius', credentials: {} }, HOME)],
  ['inverter disconnect', () => connectorsApi.disconnect(HOME)],
]

describe('per-home API calls', () => {
  it.each(perHomeCalls)('%s sends household_id', async (_, call) => {
    await call()
    expect(calls).toHaveLength(1)
    expect(calls[0]!.url.searchParams.get('household_id')).toBe(HOME)
  })

  it('omits household_id instead of sending an empty value', async () => {
    await notificationsApi.list(null)
    await recommendationsApi.list(undefined)
    expect(calls.map((c) => c.url.searchParams.has('household_id'))).toEqual([false, false])
  })

  it('lists every home conversation with the param-less call (safe as a queryFn)', async () => {
    await assistantApi.conversations()
    expect(calls[0]!.url.searchParams.has('household_id')).toBe(false)
    expect(calls[0]!.url.searchParams.get('limit')).toBe('30')
  })

  // Uploads go over XMLHttpRequest for progress, so they are checked on the fake XHR rather than fetch.
  it('uploads a document to the active home as a form field', async () => {
    FakeXhr.reset()
    FakeXhr.autoRespond = { status: 201, body: '{}' }
    vi.stubGlobal('XMLHttpRequest', FakeXhr)
    await knowledgeApi.upload(new File(['x'], 'bill.pdf'), 'electricity_bill', 'March bill', HOME)
    const form = FakeXhr.last().body as FormData
    expect(form.get('household_id')).toBe(HOME)
    expect(form.get('doc_type')).toBe('electricity_bill')
  })

  it('uploads without a home field when none is selected', async () => {
    FakeXhr.reset()
    FakeXhr.autoRespond = { status: 201, body: '{}' }
    vi.stubGlobal('XMLHttpRequest', FakeXhr)
    await knowledgeApi.upload(new File(['x'], 'bill.pdf'), 'electricity_bill', 'March bill', null)
    expect((FakeXhr.last().body as FormData).has('household_id')).toBe(false)
  })
})
