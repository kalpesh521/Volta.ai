import { describe, expect, it } from 'vitest'
import type { Conversation, ConversationMessage } from '@/api/endpoints/assistant'
import { conversationsForHome, messagesToTurns, relativeWhen, savingIsOff } from './history'

const conv = (id: string, household: string, at: string): Conversation => ({
  id,
  household_id: household,
  title: id,
  turns: 1,
  created_at: at,
  last_active_at: at,
})

describe('conversationsForHome', () => {
  const list = [
    conv('old', 'h1', '2026-11-20T10:00:00Z'),
    conv('other-home', 'h2', '2026-11-29T10:00:00Z'),
    conv('new', 'h1', '2026-11-28T10:00:00Z'),
  ]
  it('keeps the active home only, newest first', () => {
    expect(conversationsForHome(list, 'h1').map((c) => c.id)).toEqual(['new', 'old'])
  })
  it('shows all while no home is known', () => {
    expect(conversationsForHome(list, null).map((c) => c.id)).toEqual(['other-home', 'new', 'old'])
  })
})

describe('messagesToTurns', () => {
  const messages: ConversationMessage[] = [
    { id: 'm:q', role: 'user', content: 'Will my battery last?', created_at: '2026-11-29T10:00:00Z' },
    {
      id: 'm:a',
      role: 'assistant',
      content: 'Yes.',
      created_at: '2026-11-29T10:00:00Z',
      route: 'refusal',
      confidence: 'low',
      answer: {
        observation: 'Yes.',
        explanation: '',
        recommendation: '',
        estimated_impact: '',
        data_time: '',
      },
    },
  ]
  it('rebuilds user and answer turns that carry the conversation id', () => {
    const [user, assistant] = messagesToTurns('c1', 'h1', messages)
    expect(user).toMatchObject({ role: 'user', text: 'Will my battery last?' })
    expect(assistant).toMatchObject({ role: 'assistant', status: 'done' })
    if (assistant?.role !== 'assistant') throw new Error('expected an answer')
    expect(assistant.response).toMatchObject({
      conversation_id: 'c1',
      household_id: 'h1',
      route: 'refusal',
      confidence: 'low',
      answer: { observation: 'Yes.', data_time: '2026-11-29T10:00:00Z' },
    })
  })
  it('falls back to the plain content when no structured answer was stored', () => {
    const [, assistant] = messagesToTurns('c1', 'h1', [
      messages[0]!,
      {
        id: 'x',
        role: 'assistant',
        content: 'Plain text',
        created_at: '2026-11-29T10:00:00Z',
        route: 'weird',
      },
    ])
    if (assistant?.role !== 'assistant') throw new Error('expected an answer')
    expect(assistant.response?.answer.observation).toBe('Plain text')
    expect(assistant.response?.route).toBe('single')
  })
})

describe('messagesToTurns with the new answer fields', () => {
  it('keeps summary, format, the request id for feedback, the rating, and marks the turn restored', () => {
    const stored = {
      id: 'n:a',
      role: 'assistant',
      content: 'Hi!',
      created_at: '2026-11-29T10:00:00Z',
      route: 'direct',
      confidence: 'high',
      request_id: 'req-1',
      feedback: 'down',
      answer: {
        format: 'chat',
        summary: 'Hi!',
        observation: '',
        explanation: '',
        recommendation: '',
        estimated_impact: '',
        data_time: 'unavailable',
      },
    } as unknown as ConversationMessage
    const [assistant] = messagesToTurns('c1', 'h1', [stored])
    if (assistant?.role !== 'assistant') throw new Error('expected an answer')
    expect(assistant.response).toMatchObject({
      route: 'direct',
      restored: true,
      feedback: 'down',
      meta: { request_id: 'req-1' },
      answer: { format: 'chat', summary: 'Hi!' },
    })
  })
})

describe('relativeWhen', () => {
  const now = new Date(2026, 10, 29, 15, 0)
  it('reads naturally', () => {
    expect(relativeWhen(new Date(2026, 10, 29, 14, 59, 40).toISOString(), now)).toBe('Just now')
    expect(relativeWhen(new Date(2026, 10, 29, 14, 48).toISOString(), now)).toBe('12 min ago')
    expect(relativeWhen(new Date(2026, 10, 29, 9, 40).toISOString(), now)).toBe('Today 09:40')
    expect(relativeWhen(new Date(2026, 10, 28, 22, 0).toISOString(), now)).toBe('Yesterday')
    expect(relativeWhen(new Date(2026, 10, 26, 12, 0).toISOString(), now)).toBe('3 days ago')
    expect(relativeWhen(new Date(2026, 10, 10, 12, 0).toISOString(), now)).toMatch(/10 Nov/)
    expect(relativeWhen('nope', now)).toBe('')
  })
})

describe('savingIsOff', () => {
  it('is true only when the user turned saving off', () => {
    expect(savingIsOff({ save_chats: false })).toBe(true)
    expect(savingIsOff({ save_chats: true })).toBe(false)
    expect(savingIsOff(undefined)).toBe(false)
    // An older server that does not send the field yet.
    expect(savingIsOff({} as { save_chats: boolean })).toBe(false)
  })
})
