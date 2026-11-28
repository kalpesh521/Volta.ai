import { request } from '../http'

export type PlatformState = {
  flags: Record<string, { enabled: boolean; source?: string; description?: string } | boolean>
  models: { role?: string; model?: string; name?: string }[]
  budget: Record<string, unknown>
  online: Record<string, unknown>
  stores: Record<string, unknown>
  [key: string]: unknown
}

export type Readiness = { status: 'ok' | 'degraded' | 'not_ready'; [component: string]: unknown }

export const adminApi = {
  platform: () => request<PlatformState>('/v2/assistant/admin/platform'),
  setFlag: (flag: string, enabled: boolean) =>
    request<unknown>(`/v2/assistant/admin/flags/${flag}`, { method: 'PUT', body: { enabled } }),
  resetFlag: (flag: string) => request<unknown>(`/v2/assistant/admin/flags/${flag}`, { method: 'DELETE' }),
  ready: () => request<Readiness>('/ready', { auth: false }),
}
