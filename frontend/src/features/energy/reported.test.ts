import { describe, expect, it } from 'vitest'
import { fieldQuality, isDemoSource, isReported, percentOrDash } from './reported'

describe('reported values', () => {
  it('treats null, undefined and NaN as not reported, and 0 as a real reading', () => {
    expect([null, undefined, Number.NaN].map(isReported)).toEqual([false, false, false])
    expect(isReported(0)).toBe(true)
    expect(percentOrDash(null)).toBe('—')
    expect(percentOrDash(0)).toBe('0%')
    expect(percentOrDash(61.6)).toBe('62%')
  })

  it('reads field quality, counting a null value as missing', () => {
    const live = { field_quality: { 'battery.soc_percent': 'derived' as const } }
    expect(fieldQuality(live, 'battery.soc_percent', 40)).toBe('derived')
    expect(fieldQuality(live, 'battery.soc_percent', null)).toBe('missing')
    expect(fieldQuality({}, 'solar.power_kw')).toBeNull()
  })

  it('knows demo data from a connected inverter', () => {
    expect(['simulator', 'SIMULATOR', '', 'demo'].map(isDemoSource)).toEqual([true, true, true, true])
    expect(['solaredge', 'fronius', 'webhook', 'enphase'].map(isDemoSource)).toEqual([
      false,
      false,
      false,
      false,
    ])
  })
})
