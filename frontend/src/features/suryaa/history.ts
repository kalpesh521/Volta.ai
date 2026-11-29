import type { Conversation, ConversationMessage, SupervisorResponse } from '@/api/endpoints/assistant'
import type { ChatTurn } from './suryaaSlice'

const ROUTES: SupervisorResponse['route'][] = ['single', 'multi', 'exclusive', 'refusal']

/** Stored messages (oldest first) → the turns the thread renders. The conversation id is kept so the next question continues it. */
export function messagesToTurns(
  conversationId: string,
  householdId: string,
  messages: ConversationMessage[],
) {
  return messages.map((m): ChatTurn => {
    if (m.role === 'user') return { id: m.id, role: 'user', text: m.content, at: m.created_at }
    const answer = m.answer ?? {
      observation: m.content,
      explanation: '',
      recommendation: '',
      estimated_impact: '',
      data_time: null,
    }
    const route = ROUTES.find((r) => r === m.route) ?? 'single'
    return {
      id: m.id,
      role: 'assistant',
      status: 'done',
      stages: [],
      at: m.created_at,
      response: {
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
      },
    }
  })
}

/** Conversations of one home, newest first. With no home known yet, all of them. */
export function conversationsForHome(conversations: Conversation[], householdId: string | null) {
  return conversations
    .filter((c) => !householdId || c.household_id === householdId)
    .sort((a, b) => Date.parse(b.last_active_at) - Date.parse(a.last_active_at))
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
