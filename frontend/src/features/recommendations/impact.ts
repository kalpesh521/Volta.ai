import type { BadgeTone } from '@/components/app/Badge'
import type { Recommendation } from '@/api/endpoints/recommendations'

export type ImpactTier = { label: string; tone: BadgeTone }

// Per item, over its validity window (a day for plan advice). Rupees win over kWh when both exist.
const INR_HIGH = 50
const INR_MEDIUM = 10
const KWH_HIGH = 3
const KWH_MEDIUM = 1

/** Impact from what the advice is worth, never from its rank (rank 1 of three small tips is still small). */
export function impactTier(impact: Recommendation['impact']): ImpactTier | null {
  const { savings_inr: inr, energy_kwh: kwh } = impact
  if (inr != null) {
    if (inr >= INR_HIGH) return { label: 'High impact', tone: 'orange' }
    if (inr >= INR_MEDIUM) return { label: 'Medium impact', tone: 'yellow' }
    return { label: 'Low impact', tone: 'neutral' }
  }
  if (kwh != null) {
    if (kwh >= KWH_HIGH) return { label: 'High impact', tone: 'orange' }
    if (kwh >= KWH_MEDIUM) return { label: 'Medium impact', tone: 'yellow' }
    return { label: 'Low impact', tone: 'neutral' }
  }
  return null
}

/** Open = still waiting for the user's decision (new or seen) and not expired. */
export const isOpen = (item: Pick<Recommendation, 'status' | 'expired'>) =>
  !item.expired && (item.status === 'new' || item.status === 'seen')

export const decisionLabel = (status: Recommendation['status']) =>
  status === 'acted' ? 'Done' : status === 'dismissed' ? 'Dismissed' : 'Open'
