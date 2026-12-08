import { request } from '../http'

export type FeedbackReason = 'wrong_numbers' | 'didnt_answer' | 'too_long' | 'other'

export type FeedbackBody = {
  /** The answer's `meta.request_id` (or a stored message's `request_id`). */
  message_id: string
  rating: 'up' | 'down'
  reason?: FeedbackReason
  comment?: string
}

export type FeedbackOut = {
  conversation_id: string
  message_id: string
  rating: 'up' | 'down'
  reason: FeedbackReason | null
  comment: string | null
  updated_at: string
}

/** Rate one answer. Idempotent: sending again for the same message replaces the earlier rating. */
export const sendFeedback = (conversationId: string, body: FeedbackBody) =>
  request<FeedbackOut>(`/v2/assistant/conversations/${conversationId}/feedback`, { method: 'POST', body })
