import { request, requestBlob } from '../http'

export type ReportSummary = {
  id: string
  kind: 'weekly' | 'monthly'
  period_key: string
  label: string
  period_start: string
  period_end: string
  unverified: boolean
  narration: string | null
  created_at: string
  generation_kwh: number | null
  consumption_kwh: number | null
  import_kwh: number | null
  export_kwh: number | null
  self_consumption_percent: number | null
}

export type ReportDetail = ReportSummary & {
  body: {
    narrative?: string
    insights?: { title?: string; text?: string }[]
    peak_day?: { date: string; kwh: number } | null
    best_solar_day?: { date: string; kwh: number } | null
    bill?: { total_inr?: number; export_credit_inr?: number } | null
    [key: string]: unknown
  }
}

export const reportsApi = {
  list: (kind?: ReportSummary['kind']) =>
    request<{ items: ReportSummary[]; count: number }>('/v2/assistant/reports', {
      query: { kind, limit: 24 },
    }),
  detail: (id: string) => request<ReportDetail>(`/v2/assistant/reports/${id}`),
  html: (id: string) => requestBlob(`/v2/assistant/reports/${id}/html`),
}
