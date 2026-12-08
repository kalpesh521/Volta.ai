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

export const STREAM_TIMEOUT_MS = 35_000

/** The caller's signal and a 35 s ceiling, as one signal. `timedOut()` tells which of the two fired. */
function withTimeout(signal: AbortSignal | undefined, ms: number) {
  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, ms)
  const stop = () => controller.abort()
  if (signal?.aborted) controller.abort()
  else signal?.addEventListener('abort', stop, { once: true })
  return {
    signal: controller.signal,
    timedOut: () => timedOut,
    dispose: () => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', stop)
    },
  }
}

const parseFrame = (data: string): Record<string, unknown> | null => {
  try {
    const value: unknown = JSON.parse(data)
    return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
  } catch {
    return null // a malformed frame is skipped; the final frame still decides the answer
  }
}

/** Read SSE frames until `final` (the answer) or `error`. The reader is cancelled as soon as either arrives. */
export async function readAnswer(
  body: NonNullable<Response['body']>,
  onStatus: (message: string) => void,
): Promise<SupervisorResponse> {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader()
  const parse = createSseParser()
  const finish = () => void reader.cancel().catch(() => undefined)
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const frame of parse(value)) {
      const payload = parseFrame(frame.data)
      if (!payload) continue
      if (frame.event === 'status' && typeof payload.message === 'string') onStatus(payload.message)
      if (frame.event === 'final') {
        finish()
        return payload as unknown as SupervisorResponse
      }
      if (frame.event === 'error') {
        finish()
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

export async function streamAsk(options: StreamOptions): Promise<SupervisorResponse> {
  const guard = withTimeout(options.signal, STREAM_TIMEOUT_MS)
  const opts = { ...options, signal: guard.signal }
  try {
    let response = await open(opts, getAccessToken())
    if (response.status === 401) {
      const token = await refreshAccessToken()
      if (token) response = await open(opts, token)
    }
    if (!response.ok || !response.body) {
      throw toApiError(
        response.status,
        await response.json().catch(() => undefined),
        'Suryaa is unavailable right now.',
      )
    }
    return await readAnswer(response.body, options.onStatus)
  } catch (error) {
    if (guard.timedOut()) {
      throw new ApiError(504, 'assistant_timeout', 'Suryaa took too long to answer. Please ask again.')
    }
    if (guard.signal.aborted) throw new ApiError(0, 'aborted', 'Stopped.')
    if (error instanceof ApiError) throw error
    throw new ApiError(0, 'network_error', 'Can’t reach Suryaa right now. Check your connection.')
  } finally {
    guard.dispose()
  }
}
