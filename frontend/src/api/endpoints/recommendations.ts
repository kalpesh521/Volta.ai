import { request } from '../http'

export type Recommendation = {
  id: string
  kind: string
  rank: number
  title: string
  body: string
  impact: { energy_kwh: number | null; savings_inr: number | null; unverified: boolean; basis: string | null }
  narration: string | null
  status: 'new' | 'seen' | 'dismissed' | 'acted'
  valid_until: string | null
  expired: boolean
  created_at: string
}

export type RecommendationAction = 'seen' | 'dismiss' | 'acted'

/** Recommendations belong to one home: `householdId` picks it, null/omitted = the caller's primary home. */
export const recommendationsApi = {
  list: (householdId?: string | null, status?: Recommendation['status']) =>
    request<{ items: Recommendation[]; count: number }>('/v2/assistant/recommendations', {
      query: { household_id: householdId, status, limit: 20 },
    }),
  mark: (id: string, action: RecommendationAction, householdId?: string | null) =>
    request<Recommendation>(`/v2/assistant/recommendations/${id}/${action}`, {
      method: 'POST',
      query: { household_id: householdId },
    }),
}
