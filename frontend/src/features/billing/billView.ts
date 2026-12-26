import type { BillCheckStatus } from '@/api/endpoints/billing'
import type { BadgeTone } from '@/components/app/Badge'
import type { GridConfig } from '@/api/endpoints/onboarding'

const DEFAULT_SURPLUS_RATE = 3

/** The export tile says what exports are actually worth under the home's settlement mode. */
export function exportTile(grid: GridConfig): { label: string; value: string; unit?: string; footer: string } {
  switch (grid.settlement_mode) {
    case 'net_metering':
      return {
        label: 'Year-end surplus rate',
        value: `₹${(grid.surplus_settlement_inr_per_kwh ?? DEFAULT_SURPLUS_RATE).toFixed(2)}`,
        unit: '/unit',
        footer: 'Net metering: exports offset imports unit for unit',
      }
    case 'net_billing':
      return { label: 'Export rate', value: `₹${grid.export_credit_inr_per_kwh.toFixed(2)}`, unit: '/unit', footer: 'Net billing' }
    case 'gross_metering':
      return { label: 'Feed-in rate', value: `₹${grid.export_credit_inr_per_kwh.toFixed(2)}`, unit: '/unit', footer: 'Gross metering: all solar sold' }
    default:
      return { label: 'Exports', value: 'Not paid', footer: 'No export' }
  }
}

/** Energy charge headline: the flat rate, or the first slab's rate when the tariff is telescopic. */
export function energyTile(grid: GridConfig): { value: string; footer: string } {
  const first = grid.slabs?.[0]
  if (first && grid.slabs && grid.slabs.length > 1)
    return { value: `₹${first.rate.toFixed(2)}`, footer: `First ${first.upto_kwh ?? ''} units; ${grid.slabs.length} slabs` }
  return { value: `₹${grid.energy_charge_inr_per_kwh.toFixed(2)}`, footer: grid.tariff_type }
}

/** The ToD window most worth knowing: the costliest (peak), else the cheapest (solar discount). Null without ToD. */
export function keyTodWindow(grid: GridConfig): { title: string; window: string; footer: string } | null {
  const windows = grid.tod_windows ?? []
  if (!windows.length) return null
  const peak = windows.reduce((a, b) => (b.adjust_inr_per_kwh > a.adjust_inr_per_kwh ? b : a))
  const pick = peak.adjust_inr_per_kwh > 0 ? peak : windows.reduce((a, b) => (b.adjust_inr_per_kwh < a.adjust_inr_per_kwh ? b : a))
  const sign = pick.adjust_inr_per_kwh > 0 ? '+' : '−'
  return {
    title: pick.adjust_inr_per_kwh > 0 ? 'Peak window' : 'Discount window',
    window: `${pick.start} to ${pick.end}`,
    footer: `${pick.label}: ${sign}₹${Math.abs(pick.adjust_inr_per_kwh).toFixed(2)}/unit`,
  }
}

export const BILL_CHECK_BADGE: Record<BillCheckStatus, { tone: BadgeTone; label: string }> = {
  ok: { tone: 'green', label: 'Matches your meter' },
  review: { tone: 'orange', label: 'Worth a closer look' },
  not_enough_data: { tone: 'neutral', label: 'Not enough meter data' },
  unreadable: { tone: 'yellow', label: 'Could not read the bill' },
  no_tariff: { tone: 'neutral', label: 'No grid tariff' },
}
