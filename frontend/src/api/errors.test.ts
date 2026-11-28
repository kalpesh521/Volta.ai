import { describe, expect, it } from 'vitest'
import { ApiError, toApiError } from './errors'

describe('toApiError', () => {
  it('reads the app error envelope with extra details', () => {
    const error = toApiError(403, {
      success: false,
      error: { code: 'oauth_link_confirmation_required', message: 'Confirm', link_token: 'abc' },
    })
    expect(error).toBeInstanceOf(ApiError)
    expect(error.code).toBe('oauth_link_confirmation_required')
    expect(error.message).toBe('Confirm')
    expect(error.details).toEqual({ link_token: 'abc' })
    expect(error.isForbidden).toBe(true)
  })

  it('falls back to FastAPI detail strings and lists', () => {
    expect(toApiError(404, { detail: 'Not Found' }).code).toBe('not_found')
    expect(toApiError(422, { detail: [{ msg: 'field required' }] }).message).toBe('field required')
  })

  it('uses the fallback for empty bodies', () => {
    const error = toApiError(500, undefined, 'Server down')
    expect(error.message).toBe('Server down')
    expect(error.code).toBe('error')
  })
})
