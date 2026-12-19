import { describe, expect, it } from 'vitest'
import { isAlsoActive, MOBILE_TABS, NAV_ITEMS } from './navigation'

describe('NAV_ITEMS', () => {
  it('has one Bills & documents item on the canonical route', () => {
    const items = NAV_ITEMS.filter((item) => /bill|document/i.test(item.label))
    expect(items.map((item) => [item.to, item.label])).toEqual([['/app/documents', 'Bills & documents']])
    expect(NAV_ITEMS.some((item) => item.to === '/app/bills')).toBe(false)
  })

  it('keeps every bottom-bar tab in the main list', () => {
    for (const tab of MOBILE_TABS) expect(NAV_ITEMS.some((item) => item.to === tab)).toBe(true)
  })
})

describe('isAlsoActive', () => {
  const item = { alsoActiveOn: ['/app/bills'] }

  it('highlights the item on its extra paths and below them', () => {
    expect(isAlsoActive(item, '/app/bills')).toBe(true)
    expect(isAlsoActive(item, '/app/bills/what-if')).toBe(true)
  })

  it('does not match look-alike paths or items without extras', () => {
    expect(isAlsoActive(item, '/app/billsx')).toBe(false)
    expect(isAlsoActive(item, '/app/insights')).toBe(false)
    expect(isAlsoActive({}, '/app/bills')).toBe(false)
  })
})
