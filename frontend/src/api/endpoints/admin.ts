import { request } from '../http'

export type FlagSource = 'environment' | 'override'

export type ModelRow = { role: string; provider: string; model: string; available: boolean }
export type PromptRow = { active: string; registered: string[] }

/** GET /v2/assistant/admin/platform (backend `PlatformStatus`). */
export type PlatformState = {
  flags: Record<string, boolean>
  /** "override": a runtime override changes the value from the environment baseline; reset removes it. */
  flag_sources: Record<string, FlagSource>
  prompts: Record<string, PromptRow>
  models: ModelRow[]
  guard: Record<string, unknown>
  budget: Record<string, unknown>
  online: Record<string, unknown>
  stores: Record<string, string>
  routing: Record<string, unknown>
}

/** GET /v2/assistant/admin/stats: real counts from the application database ("today" = since midnight IST). */
export type PlatformStats = {
  users: number
  homes: number
  homes_set_up: number
  ai_questions_today: number
  ai_users_today: number
  day_start: string
}

export type Readiness = { status: 'ok' | 'degraded' | 'not_ready'; [component: string]: unknown }

const flagPath = (flag: string) => `/v2/assistant/admin/flags/${encodeURIComponent(flag)}`

export const adminApi = {
  platform: () => request<PlatformState>('/v2/assistant/admin/platform'),
  stats: () => request<PlatformStats>('/v2/assistant/admin/stats'),
  setFlag: (flag: string, enabled: boolean) =>
    request<{ flags: Record<string, boolean> }>(flagPath(flag), { method: 'PUT', body: { enabled } }),
  resetFlag: (flag: string) => request<{ flags: Record<string, boolean> }>(flagPath(flag), { method: 'DELETE' }),
  ready: () => request<Readiness>('/ready', { auth: false }),
}
