import { describe, expect, it } from 'vitest'
import { PLAN_TIERS_ENABLED, parseFlag } from './features'

describe('parseFlag', () => {
  it('is on only for true or 1', () => {
    expect(parseFlag('true')).toBe(true)
    expect(parseFlag(' TRUE ')).toBe(true)
    expect(parseFlag('1')).toBe(true)
  })

  it('is off when unset or anything else', () => {
    expect(parseFlag(undefined)).toBe(false)
    expect(parseFlag('')).toBe(false)
    expect(parseFlag('false')).toBe(false)
    expect(parseFlag('yes')).toBe(false)
    expect(parseFlag('0')).toBe(false)
  })
})

describe('PLAN_TIERS_ENABLED', () => {
  it('follows VITE_PLAN_TIERS_ENABLED, which is unset (off) unless a build sets it', () => {
    expect(PLAN_TIERS_ENABLED).toBe(parseFlag(import.meta.env.VITE_PLAN_TIERS_ENABLED))
  })
})
