import type { Conversation, ConversationListResponse, ConversationMessage } from '@/api/endpoints/assistant'
import type { FeedbackRating, SuryaaAnswer, SuryaaResponse } from './answer'
import type { ChatTurn } from './suryaaSlice'

const ROUTES: SuryaaResponse['route'][] = ['single', 'multi', 'exclusive', 'refusal', 'direct']

/** Fields the server sends on stored assistant messages that `assistant.ts` does not declare yet. */
type StoredMessage = ConversationMessage & {
  answer?: SuryaaAnswer | null
  request_id?: string | null
  feedback?: FeedbackRating | null
}

/** Stored messages (oldest first) → the turns the thread renders. The conversation id is kept so the next question continues it. */
export function messagesToTurns(
  conversationId: string,
  householdId: string,
  messages: ConversationMessage[],
) {
  return messages.map((stored): ChatTurn => {
    const m = stored as StoredMessage
    if (m.role === 'user') return { id: m.id, role: 'user', text: m.content, at: m.created_at }
    const answer = m.answer ?? {
      observation: m.content,
      explanation: '',
      recommendation: '',
      estimated_impact: '',
      data_time: null,
    }
    const route = ROUTES.find((r) => r === m.route) ?? 'single'
    const response: SuryaaResponse = {
      household_id: householdId,
      question: '',
      conversation_id: conversationId,
      // Stored answers have no live timestamp; the time they were given is the honest "data as of".
      answer: { ...answer, data_time: answer.data_time || m.created_at },
      confidence: m.confidence ?? 'medium',
      warnings: [],
      tools_used: [],
      // A stored answer is a record of the past: freshness was judged when it was given.
      data_freshness: null,
      sources: [],
      route,
      proposal: null,
      meta: { request_id: m.request_id ?? null },
      restored: true,
      feedback: m.feedback ?? null,
    }
    return {
      id: m.id,
      role: 'assistant',
      status: 'done',
      stages: [],
      at: m.created_at,
      response,
    }
  })
}

/** Conversations of one home, newest first. With no home known yet, all of them. */
export function conversationsForHome(conversations: Conversation[], householdId: string | null) {
  return conversations
    .filter((c) => !householdId || c.household_id === householdId)
    .sort((a, b) => Date.parse(b.last_active_at) - Date.parse(a.last_active_at))
}

/**
 * True only when the server keeps history but the user switched saving off. A missing field (an older server) reads as
 * on, so the notice never shows by mistake.
 */
export function savingIsOff(list: Pick<ConversationListResponse, 'save_chats'> | undefined) {
  return list?.save_chats === false
}

const DAY_MS = 86_400_000
const dayFormat = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' })
const timeFormat = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })

/** "Just now", "12 min ago", "Today 09:40", "Yesterday", "3 days ago", "21 Nov" — in the browser's zone. */
export function relativeWhen(iso: string, now: Date = new Date()): string {
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return ''
  const minutes = Math.floor((now.getTime() - at.getTime()) / 60_000)
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  if (at.getTime() >= startOfToday) return `Today ${timeFormat.format(at)}`
  const daysAgo = Math.ceil((startOfToday - at.getTime()) / DAY_MS)
  if (daysAgo <= 1) return 'Yesterday'
  if (daysAgo < 7) return `${daysAgo} days ago`
  return dayFormat.format(at)
}
