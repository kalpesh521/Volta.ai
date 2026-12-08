import { request } from '../http'
import type { Recommendation } from './recommendations'

export type RecommendationHistory = {
  household_id: string
  days: number
  items: (Recommendation & { acted_at?: string | null; dismissed_at?: string | null })[]
  count: number
  /** How many were acted on within `days` (by when the user acted). */
  acted_count: number
}

/** History and snooze for one home's recommendations; `householdId` null/omitted = the primary home. */
export const recommendationHistoryApi = {
  history: (householdId?: string | null, days = 30) =>
    request<RecommendationHistory>('/v2/assistant/recommendations/history', {
      query: { household_id: householdId, days, limit: 50 },
    }),
  snooze: (id: string, householdId?: string | null, hours = 4) =>
    request<Recommendation>(`/v2/assistant/recommendations/${id}/snooze`, {
      method: 'POST',
      query: { household_id: householdId, hours },
    }),
}
