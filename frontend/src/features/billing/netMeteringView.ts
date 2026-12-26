import type { NetMetering } from '@/api/endpoints/billing'
import { formatInr, formatNumber } from '@/lib/format'

const calendarDay = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const calendarShort = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })

/** "31 Mar 2027" for a YYYY-MM-DD calendar date, whatever the browser's zone. */
export const calendarDate = (iso: string) => calendarDay.format(new Date(`${iso}T12:00:00Z`))
const shortDate = (iso: string) => calendarShort.format(new Date(`${iso}T12:00:00Z`))

export const formatUnits = (kwh: number) => `${formatNumber(kwh, 1)} units`

export type NetMeteringRow = { label: string; value: string }

export type NetMeteringView =
  | { kind: 'not_applicable'; message: string }
  | {
      kind: 'bank'
      bankedNow: string
      cycleLabel: string
      rows: NetMeteringRow[]
      value: string
      valueFooter: string
      coverage: string
      notes: string[]
    }

/**
 * Whether the net-metering card is worth showing. A home without a grid tariff has nothing to bank, so the card
 * is hidden rather than explaining an empty one; while loading (no data yet) it is shown with a skeleton.
 */
export function isNetMeteringShown(data: Pick<NetMetering, 'applicable' | 'settlement_mode'> | undefined) {
  return !(data && !data.applicable && data.settlement_mode == null)
}

/** What the Bills & documents page shows for the net-metering bank. Never invents a figure: missing as "—". */
export function netMeteringView(data: NetMetering): NetMeteringView {
  const cycle = data.this_cycle
  if (!data.applicable || !cycle || !data.cycle || data.banked_kwh_now == null) {
    return { kind: 'not_applicable', message: data.reason ?? 'Banked units apply only to net-metering homes.' }
  }
  const net = cycle.net_kwh
  const netValue =
    net > 0 ? `${formatUnits(net)} drawn` : net < 0 ? `${formatUnits(-net)} sent` : formatUnits(0)
  const rate = data.settlement_rate_inr_per_kwh
  const coverage = data.coverage
  const sinceText = data.since ? calendarDate(data.since) : null
  const coverageText = [
    coverage ? `Meter data for ${coverage.days_with_data} of ${coverage.days} days` : null,
    sinceText
      ? data.opening_known
        ? `counted from ${sinceText}, the start of the settlement year`
        : `counted from ${sinceText}; units banked before that are not known`
      : null,
  ]
    .filter(Boolean)
    .join(', ')
  return {
    kind: 'bank',
    bankedNow: formatNumber(data.banked_kwh_now, 1),
    cycleLabel: `This cycle: ${shortDate(data.cycle.start)} to ${shortDate(data.cycle.end)}`,
    rows: [
      { label: 'Imported this cycle', value: formatUnits(cycle.import_kwh) },
      { label: 'Exported this cycle', value: formatUnits(cycle.export_kwh) },
      { label: 'Net this cycle', value: netValue },
      { label: 'Carried in from earlier cycles', value: formatUnits(data.banked_kwh_carried_in ?? 0) },
    ],
    value: data.value_at_settlement_inr == null ? '—' : formatInr(data.value_at_settlement_inr),
    valueFooter:
      rate != null && data.settlement_date
        ? `Estimate at ₹${rate.toFixed(2)}/unit if still banked on ${calendarDate(data.settlement_date)}`
        : 'Estimate',
    coverage: coverageText ? `${coverageText}.` : '',
    notes: data.notes,
  }
}
