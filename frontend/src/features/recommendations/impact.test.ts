import { describe, expect, it } from 'vitest'
import { decisionLabel, impactTier, isOpen } from './impact'

const impact = (savings_inr: number | null, energy_kwh: number | null = null) => ({
  savings_inr, energy_kwh, unverified: false, basis: null,
})

describe('impactTier', () => {
  it('uses rupee thresholds when a saving is known', () => {
    expect(impactTier(impact(50))?.label).toBe('High impact')
    expect(impactTier(impact(49.9))?.label).toBe('Medium impact')
    expect(impactTier(impact(10))?.label).toBe('Medium impact')
    expect(impactTier(impact(3, 9))?.label).toBe('Low impact')
  })

  it('falls back to kWh and says nothing when neither is known', () => {
    expect(impactTier(impact(null, 3.1))?.label).toBe('High impact')
    expect(impactTier(impact(null, 1))?.label).toBe('Medium impact')
    expect(impactTier(impact(null, 0.4))?.label).toBe('Low impact')
    expect(impactTier(impact(null))).toBeNull()
  })
})

describe('isOpen', () => {
  it('keeps only new and seen items that have not expired', () => {
    expect(isOpen({ status: 'new', expired: false })).toBe(true)
    expect(isOpen({ status: 'seen', expired: false })).toBe(true)
    expect(isOpen({ status: 'acted', expired: false })).toBe(false)
    expect(isOpen({ status: 'dismissed', expired: false })).toBe(false)
    expect(isOpen({ status: 'new', expired: true })).toBe(false)
  })

  it('labels decisions plainly', () => {
    expect(decisionLabel('acted')).toBe('Done')
    expect(decisionLabel('dismissed')).toBe('Dismissed')
  })
})
