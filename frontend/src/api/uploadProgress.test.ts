import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './errors'
import { FakeXhr } from './fakeXhr.testutil'
import { configureSession, uploadWithProgress } from './http'
import { isAbortError, parseXhrBody, uploadPercent, xhrError } from './uploadProgress'

describe('uploadPercent', () => {
  it('is whole percent, clamped, and 0 when the total is unknown', () => {
    expect(uploadPercent(0, 100)).toBe(0)
    expect(uploadPercent(1, 3)).toBe(33)
    expect(uploadPercent(99.9, 100)).toBe(99)
    expect(uploadPercent(100, 100)).toBe(100)
    expect(uploadPercent(150, 100)).toBe(100)
    expect(uploadPercent(50, 0)).toBe(0)
    expect(uploadPercent(Number.NaN, 10)).toBe(0)
  })
})

describe('parseXhrBody and xhrError', () => {
  it('reads JSON only when the server says it is JSON', () => {
    expect(parseXhrBody(200, '{"id":"d1"}', 'application/json; charset=utf-8')).toEqual({ id: 'd1' })
    expect(parseXhrBody(200, 'plain', 'text/plain')).toBe('plain')
    expect(parseXhrBody(204, '', '')).toBeUndefined()
    expect(parseXhrBody(500, '<html', 'application/json')).toBeUndefined()
  })

  it('maps the error envelope, FastAPI details and a network failure like request does', () => {
    const tooLarge = xhrError(413, '{"detail":"File is larger than 15 MB"}', 'application/json')
    expect([tooLarge.status, tooLarge.message]).toEqual([413, 'File is larger than 15 MB'])
    const envelope = xhrError(
      422,
      '{"success":false,"error":{"code":"unreadable","message":"No text found"}}',
      'application/json',
    )
    expect([envelope.code, envelope.message]).toEqual(['unreadable', 'No text found'])
    const offline = xhrError(0, '', '')
    expect(offline.isNetwork).toBe(true)
    expect(xhrError(502, 'Bad gateway', 'text/html', 'Try later').message).toBe('Try later')
  })
})

describe('uploadWithProgress', () => {
  let refresh: ReturnType<typeof vi.fn<() => Promise<string | null>>>
  let expired: ReturnType<typeof vi.fn<() => void>>

  beforeEach(() => {
    FakeXhr.reset()
    vi.stubGlobal('XMLHttpRequest', FakeXhr)
    refresh = vi.fn<() => Promise<string | null>>(async () => 'fresh')
    expired = vi.fn<() => void>()
    configureSession({ getAccessToken: () => 'tok', refreshAccessToken: refresh, onSessionExpired: expired })
  })
  afterEach(() => vi.unstubAllGlobals())

  const form = () => new FormData()
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

  it('posts with auth, reports bytes sent and the end of the upload, then resolves with the JSON body', async () => {
    const onProgress = vi.fn()
    const onUploaded = vi.fn()
    const done = uploadWithProgress<{ id: string }>('/knowledge/documents', form(), {
      query: { household_id: 'h1' },
      onProgress,
      onUploaded,
    })
    const xhr = FakeXhr.last()
    expect([xhr.method, xhr.url, xhr.withCredentials]).toEqual([
      'POST',
      '/api/knowledge/documents?household_id=h1',
      true,
    ])
    expect(xhr.headers.Authorization).toBe('Bearer tok')
    xhr.progress(512, 1024)
    xhr.progress(10, 0, false)
    expect(onProgress.mock.calls).toEqual([[{ loaded: 512, total: 1024 }], [{ loaded: 10, total: 0 }]])
    xhr.respond(201, '{"id":"d1"}')
    await expect(done).resolves.toEqual({ id: 'd1' })
    expect(onUploaded).toHaveBeenCalledOnce()
  })

  it('refreshes the token once on 401 and sends again', async () => {
    const done = uploadWithProgress('/knowledge/documents', form())
    FakeXhr.last().respond(401, '{"detail":"expired"}')
    await flush()
    const retry = FakeXhr.last()
    expect(FakeXhr.instances).toHaveLength(2)
    expect(retry.headers.Authorization).toBe('Bearer fresh')
    retry.respond(201, '{"id":"d2"}')
    await expect(done).resolves.toEqual({ id: 'd2' })
  })

  it('ends the session when the refresh fails', async () => {
    refresh.mockResolvedValueOnce(null)
    const done = uploadWithProgress('/knowledge/documents', form())
    FakeXhr.last().respond(401, '')
    await expect(done).rejects.toMatchObject({
      status: 401,
      message: 'Your session has ended. Please sign in again.',
    })
    expect(expired).toHaveBeenCalledOnce()
  })

  it('rejects with the parsed ApiError on a failed status', async () => {
    const done = uploadWithProgress('/knowledge/documents', form())
    FakeXhr.last().respond(503, '{"detail":"Reading photos is unavailable"}')
    const error = await done.catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 503, message: 'Reading photos is unavailable' })
  })

  it('rejects with a network ApiError when the request never arrives', async () => {
    const done = uploadWithProgress('/knowledge/documents', form())
    FakeXhr.last().fail()
    await expect(done).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })

  it('aborts the request when the signal fires, and rejects with an AbortError', async () => {
    const controller = new AbortController()
    const done = uploadWithProgress('/knowledge/documents', form(), { signal: controller.signal })
    controller.abort()
    const error = await done.catch((e: unknown) => e)
    expect(FakeXhr.last().aborted).toBe(true)
    expect(isAbortError(error)).toBe(true)
  })

  it('does not send at all when the signal is already aborted', async () => {
    const controller = new AbortController()
    controller.abort()
    await expect(uploadWithProgress('/x', form(), { signal: controller.signal })).rejects.toSatisfy(
      isAbortError,
    )
    expect(FakeXhr.instances).toHaveLength(0)
  })
})
