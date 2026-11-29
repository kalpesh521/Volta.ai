import { configureStore } from '@reduxjs/toolkit'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SupervisorResponse } from '@/api/endpoints/assistant'
import householdSlice from '@/features/household/householdSlice'
import { streamAsk } from './stream'
import suryaaSlice, { askSuryaa, conversationLoaded, newConversation } from './suryaaSlice'

vi.mock('./stream', () => ({ streamAsk: vi.fn() }))
const mockedStream = vi.mocked(streamAsk)

const answer = (conversationId: string): SupervisorResponse => ({
  household_id: 'h1',
  question: 'q',
  conversation_id: conversationId,
  answer: { observation: 'o', explanation: '', recommendation: '', estimated_impact: '', data_time: null },
  confidence: 'high',
  warnings: [],
  tools_used: [],
  data_freshness: null,
  sources: [],
  route: 'single',
  proposal: null,
})

const makeStore = () =>
  configureStore({ reducer: { suryaa: suryaaSlice.reducer, household: householdSlice.reducer } })

/** A stream that resolves when the test says so, and rejects when its signal aborts (as fetch does). */
function controllableStream() {
  let resolve!: (value: SupervisorResponse) => void
  let seenSignal: AbortSignal | undefined
  mockedStream.mockImplementationOnce(
    ({ signal }) =>
      new Promise<SupervisorResponse>((res, rej) => {
        seenSignal = signal
        resolve = res
        signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError')))
      }),
  )
  return { resolve: (id: string) => resolve(answer(id)), signal: () => seenSignal }
}

describe('suryaa conversation state', () => {
  beforeEach(() => mockedStream.mockReset())

  it('keeps the conversation id from the first answer and sends it with the next question', async () => {
    const store = makeStore()
    mockedStream.mockResolvedValueOnce(answer('c1'))
    await store.dispatch(askSuryaa('first'))
    expect(store.getState().suryaa.conversationId).toBe('c1')
    mockedStream.mockResolvedValueOnce(answer('c1'))
    await store.dispatch(askSuryaa('second'))
    expect(mockedStream.mock.calls[1]![0].conversationId).toBe('c1')
    expect(store.getState().suryaa.turns).toHaveLength(4)
  })

  it('New conversation clears the thread and id, and the next question starts a new conversation', async () => {
    const store = makeStore()
    mockedStream.mockResolvedValueOnce(answer('c1'))
    await store.dispatch(askSuryaa('first'))
    store.dispatch(newConversation())
    expect(store.getState().suryaa).toEqual({ conversationId: null, turns: [], pending: false })
    mockedStream.mockResolvedValueOnce(answer('c2'))
    await store.dispatch(askSuryaa('again'))
    expect(mockedStream.mock.calls[1]![0].conversationId).toBeNull()
  })

  it('New conversation cancels an answer still streaming, which then never lands in the new thread', async () => {
    const store = makeStore()
    const stream = controllableStream()
    const running = store.dispatch(askSuryaa('slow question'))
    expect(store.getState().suryaa.pending).toBe(true)
    store.dispatch(newConversation())
    expect(stream.signal()?.aborted).toBe(true)
    await running
    expect(store.getState().suryaa).toEqual({ conversationId: null, turns: [], pending: false })
  })

  it('a late answer for a replaced thread does not overwrite the loaded conversation', async () => {
    const store = makeStore()
    const stream = controllableStream()
    const running = store.dispatch(askSuryaa('slow question'))
    store.dispatch(conversationLoaded({ id: 'stored', turns: [] }))
    stream.resolve('old')
    await running
    expect(store.getState().suryaa.conversationId).toBe('stored')
    expect(store.getState().suryaa.pending).toBe(false)
  })
})
