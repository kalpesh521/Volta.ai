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

export type AutomationTransition = 'pause' | 'resume' | 'reject'

/** Automations belong to one home: `householdId` picks it, null/omitted = the caller's primary home. */
export const automationsApi = {
  list: (householdId?: string | null) =>
    request<Automation[]>('/v2/assistant/automations', { query: { household_id: householdId } }),
  create: (rule: Rule, householdId?: string | null) =>
    request<Automation>('/v2/assistant/automations', {
      method: 'POST',
      body: { rule },
      query: { household_id: householdId },
    }),
  approve: (id: string, fingerprint: string, householdId?: string | null) =>
    request<Automation>(`/v2/assistant/automations/${id}/approve`, {
      method: 'POST',
      body: { fingerprint },
      query: { household_id: householdId },
    }),
  transition: (id: string, action: AutomationTransition, householdId?: string | null) =>
    request<Automation>(`/v2/assistant/automations/${id}/${action}`, {
      method: 'POST',
      query: { household_id: householdId },
    }),
  remove: (id: string, householdId?: string | null) =>
    request<void>(`/v2/assistant/automations/${id}`, { method: 'DELETE', query: { household_id: householdId } }),
}
