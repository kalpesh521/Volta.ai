import { describe, expect, it } from 'vitest'
import { addsNothing, batteryVerdict, billBars, DEFAULT_WHAT_IF, paybackLabel, simulateWhatIf } from './whatIf'

describe('what-if display helpers', () => {
  it('labels payback honestly', () => {
    expect(paybackLabel(6.44, true)).toBe('6.4 yrs')
    expect(paybackLabel(null, true)).toBe('Not within 25 years')
    expect(paybackLabel(null, false)).toBe('—')
  })

  it('scales bill bars to the larger bill and never divides by zero', () => {
    const [today, after] = billBars({ current_monthly_bill_inr: 2000, new_monthly_bill_inr: 500 })
    expect(today?.width).toBe(100)
    expect(after?.width).toBe(25)
    expect(billBars({ current_monthly_bill_inr: 0, new_monthly_bill_inr: 0 })[0]?.width).toBe(0)
  })

  it('knows when nothing is added', () => {
    expect(addsNothing({ ...DEFAULT_WHAT_IF, added_kwp: 0 })).toBe(true)
    expect(addsNothing(DEFAULT_WHAT_IF)).toBe(false)
  })

  it('says when a battery does not pay', () => {
    expect(batteryVerdict({ battery_savings_year1_inr: -400 }, 5)).toMatch(/does not lower the bill/)
    expect(batteryVerdict({ battery_savings_year1_inr: 3000 }, 5)).toBeNull()
    expect(batteryVerdict({ battery_savings_year1_inr: -400 }, 0)).toBeNull()
  })
})

describe('landing teaser', () => {
  it('returns no payback when nothing is added and scales with panels', () => {
    expect(simulateWhatIf({ addedKw: 0 })).toEqual({ yearlySavings: 0, installCost: 0, paybackYears: null })
    expect(simulateWhatIf({ addedKw: 2 }).yearlySavings).toBe(simulateWhatIf({ addedKw: 1 }).yearlySavings * 2)
  })
})
