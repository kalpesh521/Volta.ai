import { describe, expect, it } from 'vitest'
import { ApiError } from '@/api/errors'
import type { Rule } from '@/api/endpoints/automations'
import { optimisticSettings } from './settingsQueries'
import { fireTiming, historySpan, serverProblems, timingWords } from './ruleStatus'

const rule = (over: Partial<Rule> = {}): Rule => ({
  dsl_version: '1.0',
  id: 'r',
  name: 'r',
  enabled: true,
  timezone: 'Asia/Kolkata',
  trigger: { kind: 'compare', metric: 'grid.export_kw', op: '>=', value: 2 },
  actions: [],
  ...over,
})

describe('fireTiming', () => {
  const now = new Date('2026-12-04T10:00:00Z')

  it('is empty for a rule that never fired', () => {
    expect(fireTiming({ last_fired_at: null, rule: rule() }, now)).toEqual({ lastFiredAt: null, cooldownUntil: null })
  })

  it('reports the cooldown end while it is running', () => {
    const timing = fireTiming({ last_fired_at: '2026-12-04T09:30:00Z', rule: rule({ cooldown_seconds: 3600 }) }, now)
    expect(timing.cooldownUntil?.toISOString()).toBe('2026-12-04T10:30:00.000Z')
  })

  it('has no cooldown once it is over, and uses the 15 minute default', () => {
    expect(fireTiming({ last_fired_at: '2026-12-04T08:00:00Z', rule: rule({ cooldown_seconds: 3600 }) }, now).cooldownUntil).toBeNull()
    expect(fireTiming({ last_fired_at: '2026-12-04T09:50:00Z', rule: rule() }, now).cooldownUntil?.toISOString()).toBe(
      '2026-12-04T10:05:00.000Z',
    )
  })
})

describe('timingWords and historySpan', () => {
  it('describes hold and wait', () => {
    expect(timingWords({ rule: rule({ for_seconds: 300, cooldown_seconds: 3600 }) })).toBe(
      'Condition must hold 5 min · waits 60 min before repeating',
    )
    expect(timingWords({ rule: rule({ for_seconds: 0 }) })).toContain('first matching reading')
  })

  it('formats the replayed span', () => {
    expect(historySpan(0.25)).toBe('6 hours')
    expect(historySpan(0)).toBe('1 hour')
    expect(historySpan(1)).toBe('1 day')
    expect(historySpan(6.8)).toBe('7 days')
  })
})

describe('serverProblems', () => {
  it('maps validator problem codes to plain words and merges repeats', () => {
    const error = new ApiError(422, 'automation_invalid', 'The rule is not valid.', {
      problems: [
        { code: 'metric_unavailable', path: 'trigger.metric', message: 'this home has no battery data' },
        { code: 'metric_unavailable', path: 'trigger.conditions[1].metric', message: 'x' },
        { code: 'something_new', path: '$', message: 'Server says no' },
      ],
    })
    expect(serverProblems(error)).toEqual([
      'Your system does not report one of these readings (for example, it has no battery).',
      'Server says no',
    ])
  })

  it('is empty for other errors', () => {
    expect(serverProblems(new ApiError(409, 'automation_limit', 'too many'))).toEqual([])
    expect(serverProblems(new Error('x'))).toEqual([])
  })
})

describe('optimisticSettings', () => {
  const now = new Date('2026-12-04T10:00:00Z')

  it('pauses with the current time and resumes clean', () => {
    expect(optimisticSettings(undefined, true, 'home_1', now)).toMatchObject({
      household_id: 'home_1',
      paused: true,
      paused_at: '2026-12-04T10:00:00.000Z',
    })
    const paused = { household_id: 'home_1', paused: true, paused_at: '2026-12-01T00:00:00Z', paused_by: 'u', cancelled_confirmations: 0 }
    expect(optimisticSettings(paused, true, 'home_1', now).paused_at).toBe('2026-12-01T00:00:00Z')
    expect(optimisticSettings(paused, false, 'home_1', now)).toMatchObject({ paused: false, paused_at: null, paused_by: null })
  })
})
