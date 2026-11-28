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

export const recommendationsApi = {
  list: (status?: Recommendation['status']) =>
    request<{ items: Recommendation[]; count: number }>('/v2/assistant/recommendations', {
      query: { status, limit: 20 },
    }),
  mark: (id: string, action: 'seen' | 'dismiss' | 'acted') =>
    request<Recommendation>(`/v2/assistant/recommendations/${id}/${action}`, { method: 'POST' }),
}
