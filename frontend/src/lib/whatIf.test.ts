import { describe, expect, it } from 'vitest'
import { simulateWhatIf } from './whatIf'

describe('simulateWhatIf', () => {
  it('returns no payback when nothing is added', () => {
    expect(simulateWhatIf({ addedKw: 0 })).toEqual({ yearlySavings: 0, installCost: 0, paybackYears: null })
  })

  it('scales savings linearly with added panels', () => {
    const one = simulateWhatIf({ addedKw: 1 })
    const two = simulateWhatIf({ addedKw: 2 })
    expect(two.yearlySavings).toBe(one.yearlySavings * 2)
    expect(one.paybackYears).toBeGreaterThan(3)
    expect(one.paybackYears).toBeLessThan(8)
  })

  it('adds battery value on top of panels', () => {
    expect(simulateWhatIf({ addedKw: 2, addedBatteryKwh: 5 }).yearlySavings).toBeGreaterThan(
      simulateWhatIf({ addedKw: 2 }).yearlySavings,
    )
  })
})
