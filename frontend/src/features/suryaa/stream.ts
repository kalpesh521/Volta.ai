import type { SupervisorResponse } from '@/api/endpoints/assistant'
import { ApiError, toApiError } from '@/api/errors'
import { buildUrl, getAccessToken, refreshAccessToken } from '@/api/http'
import { createSseParser } from '@/api/sse'

type StreamOptions = {
  question: string
  conversationId: string | null
  householdId: string | null
  signal?: AbortSignal
  onStatus: (message: string) => void
}

const open = (options: StreamOptions, token: string | null) =>
  fetch(
    buildUrl(
      options.householdId ? `/v2/assistant/${options.householdId}/ask/stream` : '/v2/assistant/me/ask/stream',
    ),
    {
      method: 'POST',
      credentials: 'include',
      signal: options.signal,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        question: options.question,
        ...(options.conversationId ? { conversation_id: options.conversationId } : {}),
      }),
    },
  )

export async function streamAsk(options: StreamOptions): Promise<SupervisorResponse> {
  let response = await open(options, getAccessToken())
  if (response.status === 401) {
    const token = await refreshAccessToken()
    if (token) response = await open(options, token)
  }
  if (!response.ok || !response.body) {
    throw toApiError(
      response.status,
      await response.json().catch(() => undefined),
      'Suryaa is unavailable right now.',
    )
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  const parse = createSseParser()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const frame of parse(value)) {
      const payload = JSON.parse(frame.data) as Record<string, unknown>
      if (frame.event === 'status' && typeof payload.message === 'string') options.onStatus(payload.message)
      if (frame.event === 'final') return payload as unknown as SupervisorResponse
      if (frame.event === 'error') {
        throw new ApiError(
          502,
          String(payload.code ?? 'assistant_error'),
          String(payload.message ?? 'Suryaa could not answer.'),
        )
      }
    }
  }
  throw new ApiError(502, 'assistant_incomplete', 'The answer was interrupted. Please ask again.')
}
