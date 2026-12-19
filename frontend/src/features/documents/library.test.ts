import { describe, expect, it } from 'vitest'
import {
  addFileTypes,
  askAboutFileHref,
  billsOf,
  checkedBill,
  countFiles,
  fileCategory,
  filterFiles,
  latestReadBill,
  LEGACY_BILLS_REDIRECT,
  libraryHref,
  parseFileFilter,
  parseLibraryParams,
  withParam,
} from './library'

type Doc = { id: string; doc_type: string; created_at: string; bill: { amount_inr: number | null } | null }

const doc = (
  id: string,
  doc_type: string,
  created_at = '2026-01-01T00:00:00Z',
  amount: number | null = null,
): Doc => ({
  id,
  doc_type,
  created_at,
  bill: doc_type === 'electricity_bill' ? { amount_inr: amount } : null,
})

const march = doc('b-mar', 'electricity_bill', '2026-03-05T10:00:00Z', 3240)
const april = doc('b-apr', 'electricity_bill', '2026-04-05T10:00:00Z', null)
const warranty = doc('w1', 'installation_warranty')
const inverter = doc('m1', 'inverter_manual')
const battery = doc('m2', 'battery_manual')
const tariff = doc('t1', 'tariff_sheet')
const all = [march, warranty, april, inverter, battery, tariff]

describe('fileCategory', () => {
  it('groups every manual under one filter and leaves team-only types out of the chips', () => {
    expect(fileCategory('electricity_bill')).toBe('bill')
    expect(fileCategory('installation_warranty')).toBe('warranty')
    expect(fileCategory('inverter_manual')).toBe('manual')
    expect(fileCategory('battery_manual')).toBe('manual')
    expect(fileCategory('tariff_sheet')).toBeNull()
  })
})

describe('filterFiles and countFiles', () => {
  it('shows everything under All and only the matching type otherwise', () => {
    expect(filterFiles(all, 'all')).toEqual(all)
    expect(filterFiles(all, 'bill')).toEqual([march, april])
    expect(filterFiles(all, 'warranty')).toEqual([warranty])
    expect(filterFiles(all, 'manual')).toEqual([inverter, battery])
  })

  it('counts each chip; All includes files no other chip shows', () => {
    expect(countFiles(all)).toEqual({ all: 6, bill: 2, warranty: 1, manual: 2 })
    expect(countFiles([])).toEqual({ all: 0, bill: 0, warranty: 0, manual: 0 })
  })
})

describe('billsOf and latestReadBill', () => {
  it('lists bills newest upload first whatever the server order', () => {
    expect(billsOf(all).map((b) => b.id)).toEqual(['b-apr', 'b-mar'])
  })

  it('takes the headline figures from the newest bill Volta could read', () => {
    expect(latestReadBill(billsOf(all))).toBe(march)
    expect(latestReadBill([april])).toBeUndefined()
  })
})

describe('checkedBill', () => {
  const bills = billsOf(all)

  it('shows the newest bill by default', () => {
    expect(checkedBill(bills, null)).toEqual({ bill: april, isLatest: true })
  })

  it('shows the bill picked in the URL and says it is not the latest', () => {
    expect(checkedBill(bills, 'b-mar')).toEqual({ bill: march, isLatest: false })
  })

  it('treats picking the newest bill as the default', () => {
    expect(checkedBill(bills, 'b-apr')).toEqual({ bill: april, isLatest: true })
  })

  it('falls back to the newest when the picked bill is gone', () => {
    expect(checkedBill(bills, 'deleted')).toEqual({ bill: april, isLatest: true })
  })

  it('is null without bills', () => {
    expect(checkedBill([], 'b-mar')).toBeNull()
  })
})

describe('URL parameters', () => {
  it('reads a known filter and ignores anything else', () => {
    expect(parseFileFilter('bill')).toBe('bill')
    expect(parseFileFilter('manual')).toBe('manual')
    expect(parseFileFilter('BILL')).toBe('all')
    expect(parseFileFilter('electricity_bill')).toBe('all')
    expect(parseFileFilter(null)).toBe('all')
  })

  it('reads the filter and the picked bill together', () => {
    expect(parseLibraryParams(new URLSearchParams('type=warranty&bill=b-mar'))).toEqual({
      filter: 'warranty',
      billId: 'b-mar',
    })
    expect(parseLibraryParams(new URLSearchParams('bill='))).toEqual({ filter: 'all', billId: null })
  })

  it('sets and clears one parameter without touching the others or the input', () => {
    const params = new URLSearchParams('type=bill&utm=mail')
    expect(withParam(params, 'bill', 'b-mar').toString()).toBe('type=bill&utm=mail&bill=b-mar')
    expect(withParam(params, 'type', 'all').toString()).toBe('utm=mail')
    expect(withParam(params, 'type', null).toString()).toBe('utm=mail')
    expect(params.toString()).toBe('type=bill&utm=mail')
  })

  it('builds links to the page', () => {
    expect(libraryHref()).toBe('/app/documents')
    expect(libraryHref({ filter: 'all' })).toBe('/app/documents')
    expect(libraryHref({ filter: 'bill', billId: 'b-mar' })).toBe('/app/documents?type=bill&bill=b-mar')
  })

  it('sends the old Bills page to the bill filter', () => {
    expect(LEGACY_BILLS_REDIRECT).toBe('/app/documents?type=bill')
  })
})

describe('addFileTypes', () => {
  it('puts the bill first once a bill is on file', () => {
    expect(addFileTypes(true).map((t) => t.value)).toEqual(['electricity_bill', 'installation_warranty'])
  })

  it('leaves the bill to the "No bills yet" card until then', () => {
    expect(addFileTypes(false).map((t) => t.value)).toEqual(['installation_warranty'])
  })
})

describe('askAboutFileHref', () => {
  it('opens Ask Suryaa with an encoded question about the file', () => {
    expect(askAboutFileHref('March bill & co')).toBe(
      `/app/suryaa?q=${encodeURIComponent('What does “March bill & co” say?')}`,
    )
  })
})
