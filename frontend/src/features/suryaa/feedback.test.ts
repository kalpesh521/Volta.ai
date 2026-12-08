import { describe, expect, it, vi } from 'vitest'
import { sendFeedback } from '@/api/endpoints/feedback'
import type { SuryaaResponse } from './answer'
import { feedbackKey, submitFeedback } from './feedback'

vi.mock('@/api/endpoints/feedback', () => ({ sendFeedback: vi.fn(async () => ({})) }))
const mocked = vi.mocked(sendFeedback)

const response = (conversationId: string | null, requestId: string | null) =>
  ({ conversation_id: conversationId, meta: requestId ? { request_id: requestId } : null }) as unknown as SuryaaResponse

describe('feedbackKey', () => {
  it('needs both the conversation and the request id', () => {
    expect(feedbackKey(response('c1', 'r1'))).toEqual({ conversationId: 'c1', messageId: 'r1' })
    expect(feedbackKey(response(null, 'r1'))).toBeNull()
    expect(feedbackKey(response('c1', null))).toBeNull()
  })
})

describe('submitFeedback', () => {
  it('posts the rating for the answer', async () => {
    await submitFeedback({ conversationId: 'c1', messageId: 'r1' }, 'up')
    expect(mocked).toHaveBeenLastCalledWith('c1', { message_id: 'r1', rating: 'up' })
  })
  it('sends the reason with a thumbs down', async () => {
    await submitFeedback({ conversationId: 'c1', messageId: 'r1' }, 'down', 'wrong_numbers')
    expect(mocked).toHaveBeenLastCalledWith('c1', { message_id: 'r1', rating: 'down', reason: 'wrong_numbers' })
  })
})
