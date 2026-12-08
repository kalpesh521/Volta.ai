import { useState } from 'react'
import { sendFeedback, type FeedbackReason } from '@/api/endpoints/feedback'
import { errorMessage } from '@/api/errors'
import type { FeedbackRating, SuryaaResponse } from './answer'

export const FEEDBACK_REASONS: { value: FeedbackReason; label: string }[] = [
  { value: 'wrong_numbers', label: 'Wrong numbers' },
  { value: 'didnt_answer', label: 'Didn’t answer my question' },
  { value: 'too_long', label: 'Too long' },
  { value: 'other', label: 'Other' },
]

export type FeedbackKey = { conversationId: string; messageId: string }

/** Where a rating is stored: the conversation and the answer's request id. Null when either is unknown. */
export function feedbackKey(response: SuryaaResponse): FeedbackKey | null {
  const messageId = response.meta?.request_id
  const conversationId = response.conversation_id
  return messageId && conversationId ? { conversationId, messageId } : null
}

export function submitFeedback(key: FeedbackKey, rating: FeedbackRating, reason?: FeedbackReason) {
  return sendFeedback(key.conversationId, {
    message_id: key.messageId,
    rating,
    ...(reason ? { reason } : {}),
  })
}

/** Thumbs state for one answer: optimistic, reverted with a short message if the server refuses. */
export function useAnswerFeedback(response: SuryaaResponse) {
  const key = feedbackKey(response)
  const [rating, setRating] = useState<FeedbackRating | null>(response.feedback ?? null)
  const [reason, setReason] = useState<FeedbackReason | null>(null)
  const [error, setError] = useState<string | null>(null)

  const send = async (next: FeedbackRating, nextReason?: FeedbackReason) => {
    if (!key) return
    const before = { rating, reason }
    setRating(next)
    setReason(nextReason ?? null)
    setError(null)
    try {
      await submitFeedback(key, next, nextReason)
    } catch (cause) {
      setRating(before.rating)
      setReason(before.reason)
      setError(errorMessage(cause, 'Couldn’t save your feedback. Please try again.'))
    }
  }

  return {
    enabled: key !== null,
    rating,
    reason,
    error,
    rate: (next: FeedbackRating) => void send(next),
    explain: (why: FeedbackReason) => void send('down', why),
  }
}
