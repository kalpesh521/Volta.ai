import { describe, expect, it } from 'vitest'
import { qk } from './queryKeys'

describe('query keys', () => {
  it('scopes energy keys by household so invalidating one home leaves others cached', () => {
    expect(qk.energy.live('home_a')).toEqual(['energy', 'home_a', 'live'])
    expect(qk.energy.daily('home_a', '2026-11-28').slice(0, 2)).toEqual(qk.energy.all('home_a'))
    expect(qk.energy.live('home_b')[1]).not.toBe(qk.energy.live('home_a')[1])
  })

  it('nests detail keys under their list key', () => {
    expect(qk.report('r1').slice(0, 1)).toEqual(qk.reports().slice(0, 1))
    expect(qk.conversation('c1').slice(0, 2)).toEqual([...qk.conversations])
  })
})
