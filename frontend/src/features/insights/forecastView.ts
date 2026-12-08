import type { BatteryPlan, BestTime } from '@/api/endpoints/insights'
import { formatInr } from '@/lib/format'

/** Five evenly spaced axis labels taken from the series' own "HH:MM" hours (start, quarters, end). */
export function axisLabels(hours: readonly string[]): string[] {
  if (hours.length < 2) return [...hours]
  const last = hours.length - 1
  return [0, 0.25, 0.5, 0.75, 1].map((f) => (hours[Math.round(f * last)] ?? '').slice(0, 2))
}

/** "Full ~12:00 · reserve 20%" when the plan fills the battery, else its peak, e.g. "Peaks 84% ~13:00 · reserve 20%". */
export function batteryHeadline(plan: BatteryPlan): string {
  const reserve = `reserve ${Math.round(plan.reserve_percent)}%`
  if (!plan.points.length) return reserve
  const full = plan.points.find((p) => p.soc >= 99.5)
  if (full) return `Full ~${full.hour} · ${reserve}`
  const peak = plan.points.reduce((best, p) => (p.soc > best.soc ? p : best))
  return `Peaks ${Math.round(peak.soc)}% ~${peak.hour} · ${reserve}`
}

/** What one run at the suggested time saves, in words a homeowner reads at a glance. */
export function savingLabel(item: BestTime): string {
  if (item.saving_inr === null) return 'Fits your load limit'
  if (item.saving_inr < 0.5) return 'Already the cheapest'
  return `~${formatInr(item.saving_inr)} per run`
}
