import { describe, expect, it } from 'vitest'
import { qk } from './queryKeys'

describe('query keys', () => {
  it('scopes energy keys by household so invalidating one home leaves others cached', () => {
    expect(qk.energy.live('home_a')).toEqual(['energy', 'home_a', 'live'])
    expect(qk.energy.daily('home_a', '2026-11-28').slice(0, 2)).toEqual(qk.energy.all('home_a'))
    expect(qk.energy.live('home_b')[1]).not.toBe(qk.energy.live('home_a')[1])
  })

  it.each([
    ['recommendations', qk.recommendations],
    ['automations', qk.automations],
    ['notifications', qk.notifications],
    ['documents', qk.documents],
    ['conversations', qk.conversationsFor],
    ['memory', qk.memoryFor],
  ] as const)('keys %s by home so two homes never share a cache entry', (_, key) => {
    expect(key('home_a')).toContain('home_a')
    expect(key('home_a')).not.toEqual(key('home_b'))
    expect(key(null)).not.toEqual(key('home_a'))
  })

  it('keeps per-home lists under the prefixes used to invalidate them', () => {
    expect(qk.documents('home_a').slice(0, 2)).toEqual([...qk.documentsAll])
    expect(qk.conversationsFor('home_a').slice(0, 2)).toEqual([...qk.conversations])
    expect(qk.recommendations('home_a', 'new').slice(0, 2)).toEqual(['recommendations', 'home_a'])
    expect(qk.conversationsFor('home_a')).not.toEqual(qk.conversation('home_a'))
  })

  it('nests detail keys under their list key', () => {
    expect(qk.report('r1').slice(0, 1)).toEqual(qk.reports().slice(0, 1))
    expect(qk.conversation('c1').slice(0, 2)).toEqual([...qk.conversations])
  })
})
