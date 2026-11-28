import { request } from '../http'

export type Condition =
  | { kind: 'compare'; metric: string; op: '>' | '>=' | '<' | '<=' | '==' | '!='; value: number | boolean }
  | { kind: 'all' | 'any'; conditions: Condition[] }
  | { kind: 'not'; condition: Condition }

export type RuleAction =
  | { kind: 'notify'; channel: 'app' | 'push' | 'email'; template: string; params?: Record<string, unknown> }
  | {
      kind: 'propose_device_action'
      action: 'turn_on' | 'turn_off' | 'set_level'
      device: string
      level_percent?: number
      duration_minutes?: number
    }

export type Rule = {
  dsl_version: '1.0'
  id: string
  name: string
  enabled: boolean
  timezone: string
  trigger: Condition
  for_seconds?: number
  cooldown_seconds?: number
  max_fires_per_day?: number
  schedule?: { windows: { start: string; end: string }[]; weekdays?: string[] }
  actions: RuleAction[]
}

export type Automation = {
  id: string
  rule_id: string
  name: string
  status: 'pending_approval' | 'active' | 'paused' | 'rejected'
  source: 'agent' | 'api'
  summary: string
  rule: Rule
  fingerprint: string
  dry_run: {
    fired_count?: number
    per_day?: Record<string, number>
    per_day_max?: number
    history_days?: number
    noisy?: boolean
    readings_used?: number
    [key: string]: unknown
  }
  pause_reason: string | null
  approved_at: string | null
  last_fired_at: string | null
  fire_count: number
  created_at: string
}

export const automationsApi = {
  list: () => request<Automation[]>('/v2/assistant/automations'),
  create: (rule: Rule) =>
    request<Automation>('/v2/assistant/automations', { method: 'POST', body: { rule } }),
  approve: (id: string, fingerprint: string) =>
    request<Automation>(`/v2/assistant/automations/${id}/approve`, { method: 'POST', body: { fingerprint } }),
  transition: (id: string, action: 'pause' | 'resume' | 'reject') =>
    request<Automation>(`/v2/assistant/automations/${id}/${action}`, { method: 'POST' }),
  remove: (id: string) => request<void>(`/v2/assistant/automations/${id}`, { method: 'DELETE' }),
}
