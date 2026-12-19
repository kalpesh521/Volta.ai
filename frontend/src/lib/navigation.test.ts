import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { loginPathFor, rememberReturnTo, safeNext, takeReturnTo } from './navigation'

describe('safeNext', () => {
  it('only allows same-origin relative redirects', () => {
    expect(safeNext('/app/documents')).toBe('/app/documents')
    expect(safeNext('//evil.example')).toBe('/app')
    expect(safeNext('/\\evil.example')).toBe('/app')
    expect(safeNext('https://evil.example')).toBe('/app')
    expect(safeNext(null)).toBe('/app')
  })
})

describe('loginPathFor', () => {
  it('brings the user back to the consent page with its request id after sign-in', () => {
    const login = loginPathFor('/oauth/consent?request=r1&x=a b')
    const next = new URLSearchParams(login.split('?')[1]).get('next')
    expect(login.startsWith('/login?next=')).toBe(true)
    expect(next).toBe('/oauth/consent?request=r1&x=a b')
    expect(safeNext(next)).toBe('/oauth/consent?request=r1&x=a b')
  })
})

describe('return path across Google sign-in', () => {
  beforeEach(() => {
    const store = new Map<string, string>()
    vi.stubGlobal('sessionStorage', {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('is read once, then falls back to the app', () => {
    rememberReturnTo('/oauth/consent?request=r1')
    expect(takeReturnTo()).toBe('/oauth/consent?request=r1')
    expect(takeReturnTo()).toBe('/app')
  })

  it('never remembers an off-site target, and a sign-in without one clears an old value', () => {
    rememberReturnTo('https://evil.example')
    expect(takeReturnTo()).toBe('/app')
    rememberReturnTo('/app/documents')
    rememberReturnTo(null)
    expect(takeReturnTo()).toBe('/app')
  })
})
