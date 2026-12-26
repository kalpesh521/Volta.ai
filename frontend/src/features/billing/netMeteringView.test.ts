import { describe, expect, it } from 'vitest'
import type { NetMetering } from '@/api/endpoints/billing'
import { formatInr } from '@/lib/format'
import { calendarDate, isNetMeteringShown, netMeteringView } from './netMeteringView'

const base: NetMetering = {
  household_id: 'home_1',
  applicable: true,
  reason: null,
  settlement_mode: 'net_metering',
  billing_cycle: 'monthly',
  cycle: { start: '2026-12-01', end: '2026-12-31' },
  this_cycle: {
    start: '2026-12-01',
    end: '2026-12-31',
    import_kwh: 40,
    export_kwh: 64,
    net_kwh: -24,
    banked_kwh_in: 246,
    banked_kwh_out: 270,
    billed_kwh: 0,
    days: 8,
    days_with_data: 8,
  },
  past_cycles: [],
  banked_kwh_carried_in: 246,
  banked_kwh_now: 270,
  settlement_rate_inr_per_kwh: 3,
  value_at_settlement_inr: 810,
  value_is_estimate: true,
  settlement_month: 3,
  settlement_year_start: '2026-04-01',
  settlement_date: '2027-03-31',
  since: '2026-09-10',
  opening_known: false,
  coverage: { days_with_data: 88, days: 90 },
  notes: ['note'],
  tariff_verified: false,
  as_of: '2026-12-08T10:00:00+05:30',
}

describe('netMeteringView', () => {
  it('shows the bank, this cycle and the estimate', () => {
    const view = netMeteringView(base)
    if (view.kind !== 'bank') throw new Error('expected bank')
    expect(view.bankedNow).toBe('270.0')
    expect(view.rows.map((r) => r.value)).toEqual(['40.0 units', '64.0 units', '24.0 units sent', '246.0 units'])
    expect(view.value).toBe(formatInr(810))
    expect(view.valueFooter).toBe('Estimate at ₹3.00/unit if still banked on 31 Mar 2027')
    expect(view.coverage).toBe(
      `Meter data for 88 of 90 days, counted from ${calendarDate('2026-09-10')}; units banked before that are not known.`,
    )
    expect(view.cycleLabel).toContain(' to ')
  })

  it('says units were drawn when import is larger and the opening is known', () => {
    const view = netMeteringView({ ...base, opening_known: true, since: '2026-04-01', this_cycle: { ...base.this_cycle!, net_kwh: 12.34 } })
    if (view.kind !== 'bank') throw new Error('expected bank')
    expect(view.rows[2]?.value).toBe('12.3 units drawn')
    expect(view.coverage).toContain('the start of the settlement year')
  })

  it('explains when banking does not apply', () => {
    const view = netMeteringView({
      ...base,
      applicable: false,
      reason: 'Your tariff uses net billing: exported units are credited in rupees on each bill, so there are no banked units.',
      this_cycle: null,
      cycle: null,
      banked_kwh_now: null,
    })
    expect(view).toEqual({ kind: 'not_applicable', message: expect.stringContaining('net billing') })
  })

  it('formats calendar dates independent of the browser zone', () => {
    expect(calendarDate('2027-03-31')).toMatch(/^31 Mar 2027$/)
  })
})

describe('isNetMeteringShown', () => {
  it('hides the card only for a home that cannot bank units at all', () => {
    expect(isNetMeteringShown(undefined)).toBe(true)
    expect(isNetMeteringShown({ applicable: true, settlement_mode: 'net_metering' })).toBe(true)
    expect(isNetMeteringShown({ applicable: false, settlement_mode: 'net_billing' })).toBe(true)
    expect(isNetMeteringShown({ applicable: false, settlement_mode: null })).toBe(false)
  })
})
