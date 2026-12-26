import { beforeEach, describe, expect, it, vi } from 'vitest'

const scrollToTop = vi.fn()
vi.mock('@/lib/scroller', () => ({ scrollToTop: () => scrollToTop() }))

const { scrollOnNavigate } = await import('./scrollOnNavigate')

type State = Parameters<Parameters<Parameters<typeof scrollOnNavigate>[0]['subscribe']>[0]>[0]

function fakeRouter(pathname = '/') {
  let listener: (s: State) => void = () => {}
  const state: State = { location: { pathname, hash: '' }, historyAction: 'POP', navigation: { state: 'idle' } }
  return {
    state,
    subscribe: (fn: (s: State) => void) => {
      listener = fn
      return () => {}
    },
    go: (pathname: string, historyAction = 'PUSH', hash = '', nav = 'idle') =>
      listener({ location: { pathname, hash }, historyAction, navigation: { state: nav } }),
  }
}

describe('scrollOnNavigate', () => {
  beforeEach(() => {
    scrollToTop.mockClear()
    vi.stubGlobal('requestAnimationFrame', (cb: () => void) => cb())
  })

  it('opens a page reached by a link at the top', () => {
    const r = fakeRouter('/')
    scrollOnNavigate(r)
    r.go('/how-it-works')
    expect(scrollToTop).toHaveBeenCalled()
  })

  it('leaves back/forward, same-page and anchor links alone, and waits for loading to finish', () => {
    const r = fakeRouter('/')
    scrollOnNavigate(r)
    r.go('/suryaa', 'PUSH', '', 'loading')
    r.go('/', 'PUSH')
    r.go('/safety', 'POP')
    r.go('/installers', 'PUSH', '#form')
    expect(scrollToTop).not.toHaveBeenCalled()
  })
})
