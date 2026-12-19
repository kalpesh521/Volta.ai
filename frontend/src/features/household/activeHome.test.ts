import { describe, expect, it } from 'vitest'
import type { Home, HomeList, OnboardingSummary } from '@/api/endpoints/onboarding'
import {
  activeHomeStorageKey,
  fallbackCompleteHome,
  homeChipLabel,
  homeLabel,
  homeSystemLabel,
  needsResolve,
  resolveActiveHome,
} from './activeHome'

const home = (id: string, extra: Partial<Home> = {}): Home => ({
  household_id: id,
  is_primary: false,
  is_complete: true,
  system_type: 'Hybrid',
  location: null,
  last_step: 'appliances',
  ...extra,
})

const list: HomeList = {
  primary_household_id: 'h_primary',
  homes: [
    home('h_primary', { is_primary: true, location: 'Pune, Maharashtra' }),
    home('h_second', { is_complete: false, location: null, system_type: 'On-grid' }),
  ],
}

describe('resolveActiveHome', () => {
  it('restores the stored choice when that home still exists', () => {
    expect(resolveActiveHome(list, 'h_second')).toBe('h_second')
  })

  it('falls back to the primary when the stored home is gone or nothing is stored', () => {
    expect(resolveActiveHome(list, 'h_deleted')).toBe('h_primary')
    expect(resolveActiveHome(list, null)).toBe('h_primary')
  })

  it('uses the first home when the primary id is missing or stale', () => {
    expect(resolveActiveHome({ primary_household_id: 'gone', homes: [home('a'), home('b')] }, null)).toBe('a')
    expect(
      resolveActiveHome(
        { primary_household_id: null, homes: [home('a'), home('b', { is_primary: true })] },
        null,
      ),
    ).toBe('b')
  })

  it('returns null for an account with no homes', () => {
    expect(resolveActiveHome({ primary_household_id: null, homes: [] }, 'x')).toBeNull()
    expect(resolveActiveHome(undefined, 'x')).toBeNull()
  })

  it('flags a selection that no longer matches the list', () => {
    expect(needsResolve(list, 'h_second')).toBe(false)
    expect(needsResolve(list, null)).toBe(true)
    expect(needsResolve(list, 'h_deleted')).toBe(true)
    expect(needsResolve({ primary_household_id: null, homes: [] }, null)).toBe(false)
  })
})

describe('home labels', () => {
  const summary = { system: { inverter_capacity_kw: 5, system_type: 'Hybrid' } } as OnboardingSummary

  it('names a home by city, else by position', () => {
    expect(homeLabel(list.homes[0]!, list.homes)).toBe('Pune')
    expect(homeLabel(list.homes[1]!, list.homes)).toBe('Home 2')
  })

  it('adds capacity only when the summary is known', () => {
    expect(homeSystemLabel(list.homes[1]!)).toBe('On-grid')
    expect(homeChipLabel(list.homes[0]!, list.homes, summary)).toBe('5 kW Hybrid · Pune')
  })

  it('never shows "undefined" when the summary is partial', () => {
    const partial = { ...summary, system: { ...summary.system, inverter_capacity_kw: undefined } } as unknown as typeof summary
    expect(homeChipLabel(list.homes[0]!, list.homes, partial)).toBe(`${list.homes[0]!.system_type} · Pune`)
  })

  it('keys stored choices per user', () => {
    expect(activeHomeStorageKey('u1')).toBe('volta-active-home:u1')
  })
})

describe('fallbackCompleteHome', () => {
  it('prefers the primary home when it is set up', () => {
    expect(fallbackCompleteHome(list, 'h_second')?.household_id).toBe('h_primary')
  })

  it('skips the excluded and unfinished homes', () => {
    expect(fallbackCompleteHome(list, 'h_primary')).toBeNull()
    const other: HomeList = {
      primary_household_id: 'p',
      homes: [home('p', { is_complete: false }), home('c')],
    }
    expect(fallbackCompleteHome(other, 'p')?.household_id).toBe('c')
  })
})
