import type { ReportSummary } from '@/api/endpoints/reports'
import type { BadgeTone } from '@/components/app/Badge'

const monthLabel = new Intl.DateTimeFormat('en-IN', { month: 'short', timeZone: 'UTC' })
const dayMonthLabel = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const noon = (iso: string) => new Date(`${iso}T12:00:00Z`)

/** Bar label from the period itself: "Oct" for a month, "9 Nov" (its Monday) for a week. */
export function trendLabel(report: Pick<ReportSummary, 'kind' | 'period_start'>): string {
  const start = noon(report.period_start)
  return report.kind === 'monthly' ? monthLabel.format(start) : dayMonthLabel.format(start)
}

/**
 * The last `max` reports of ONE kind, oldest first. Weeks and months are never mixed on one axis: with the "All" filter
 * the kind of the newest report is used.
 */
export function trendSeries<T extends Pick<ReportSummary, 'kind' | 'period_start'>>(newestFirst: readonly T[], max = 8): T[] {
  const kind = newestFirst[0]?.kind
  return newestFirst
    .filter((r) => r.kind === kind)
    .slice(0, max)
    .reverse()
}

/** The report's real state: complete when every day had readings, else how many did. */
export function reportStatus(
  report: Pick<ReportSummary, 'days_with_data' | 'days_expected'>,
): { label: string; tone: BadgeTone } {
  if (report.days_with_data >= report.days_expected) return { label: 'Complete', tone: 'green' }
  return { label: `Partial · ${report.days_with_data}/${report.days_expected} days`, tone: 'yellow' }
}

/** A week is not a billing period, so its figure is the grid cost of those days, not an electricity bill. */
export const billLabel = (kind: ReportSummary['kind']) =>
  kind === 'weekly' ? 'Grid cost this week (est.)' : 'Electricity bill (est.)'
