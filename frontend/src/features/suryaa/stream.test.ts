import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/errors'
import { readAnswer } from './stream'

/** A byte stream of the given chunks that records whether it was cancelled. */
function body(chunks: string[]) {
  const encoder = new TextEncoder()
  const state = { cancelled: false }
  const stream = new ReadableStream<Uint8Array<ArrayBuffer>>({
    pull(controller) {
      const next = chunks.shift()
      if (next === undefined) controller.close()
      else controller.enqueue(encoder.encode(next))
    },
    cancel() {
      state.cancelled = true
    },
  })
  return { stream, state }
}

const frame = (event: string, data: string) => `event: ${event}\ndata: ${data}\n\n`

describe('readAnswer', () => {
  it('reports status, skips a malformed frame and returns the final answer', async () => {
    const onStatus = vi.fn()
    const { stream } = body([
      frame('status', '{"message":"Reading your data…"}'),
      frame('status', '{not json'),
      frame('final', '{"route":"single","answer":{"summary":"Done"}}'),
    ])
    const answer = await readAnswer(stream, onStatus)
    expect(onStatus).toHaveBeenCalledWith('Reading your data…')
    expect(answer).toMatchObject({ route: 'single', answer: { summary: 'Done' } })
  })

  it('stops reading once the final frame arrives', async () => {
    const { stream, state } = body([frame('final', '{"route":"single"}'), frame('status', '{"message":"late"}')])
    const onStatus = vi.fn()
    await readAnswer(stream, onStatus)
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(onStatus).not.toHaveBeenCalled()
    expect(state.cancelled).toBe(true)
  })

  it('turns an error frame into an ApiError', async () => {
    const { stream } = body([frame('error', '{"code":"assistant_timeout","message":"Too slow"}')])
    await expect(readAnswer(stream, vi.fn())).rejects.toMatchObject({ code: 'assistant_timeout', message: 'Too slow' })
  })

  it('an answer that never finishes is an interruption', async () => {
    const { stream } = body([frame('status', '{"message":"x"}')])
    await expect(readAnswer(stream, vi.fn())).rejects.toBeInstanceOf(ApiError)
  })
})
