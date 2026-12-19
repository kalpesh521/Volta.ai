import { describe, expect, it } from 'vitest'
import type { ApplianceRow } from '@/features/energy/flowView'
import { APPLIANCES_ANCHOR, APPLIANCES_HREF, activityOf } from './appliances'

const row = (state: ApplianceRow['state']): ApplianceRow => ({
  id: 'x',
  name: 'X',
  ratedKw: 1,
  critical: false,
  controllable: true,
  state,
})

describe('appliance helpers', () => {
  it('reads the activity of a row, "none" without a reading', () => {
    expect(activityOf(row({ kind: 'not_metered' }))).toBe('none')
    expect(activityOf(row({ kind: 'simulated', activity: 'standby', running: false, kw: 0 }))).toBe('standby')
    expect(activityOf(row({ kind: 'metered', activity: 'on', running: true, kw: 2 }))).toBe('on')
  })

  it('links to the card anchor on Live Flow', () => {
    expect(APPLIANCES_HREF).toBe(`/app/flow#${APPLIANCES_ANCHOR}`)
  })
})
