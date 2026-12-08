import { describe, expect, it } from 'vitest'
import {
  actionTitle,
  checkLabel,
  checkOutcome,
  checkRows,
  confirmLabel,
  isCheckStatus,
  remainingFraction,
  remainingMs,
} from './confirmation'

describe('checkOutcome', () => {
  it('shows pass and an off kill switch as ok', () => {
    expect(checkOutcome('pass')).toBe('ok')
    expect(checkOutcome('off')).toBe('ok')
  })

  it('shows fail and a blocked kill switch as failed (never a green tick)', () => {
    expect(checkOutcome('fail')).toBe('failed')
    expect(checkOutcome('blocked')).toBe('failed')
  })

  it('hides not_applicable and unknown values', () => {
    expect(checkOutcome('not_applicable')).toBe('hidden')
    expect(checkOutcome(true)).toBe('hidden')
    expect(checkOutcome('maybe')).toBe('hidden')
  })

  it('recognises only the backend statuses', () => {
    expect(isCheckStatus('pass')).toBe(true)
    expect(isCheckStatus('PASS')).toBe(false)
    expect(isCheckStatus(1)).toBe(false)
  })
})

describe('checkRows', () => {
  it('drops not-applicable checks, puts failures first and uses friendly labels', () => {
    const rows = checkRows({
      rbac: 'pass',
      prompt_injection: 'pass',
      battery_reserve: 'fail',
      level_bounds: 'not_applicable',
      kill_switch: 'off',
    })
    expect(rows.map((r) => r.key)).toEqual(['battery_reserve', 'rbac', 'prompt_injection', 'kill_switch'])
    expect(rows[0]).toEqual({ key: 'battery_reserve', label: 'Battery stays above reserve', outcome: 'failed' })
    expect(rows.find((r) => r.key === 'rbac')?.label).toBe("You're allowed to control this")
  })

  it('never shows internal check names to the homeowner', () => {
    const keys = [
      'rbac', 'prompt_injection', 'critical_device', 'device_controllable', 'telemetry_freshness',
      'grid_outage', 'duplicate_action', 'kill_switch', 'battery_reserve', 'device_power', 'level_bounds',
    ]
    for (const key of keys) {
      const label = checkLabel(key)
      expect(label).not.toContain('_')
      expect(label.toLowerCase()).not.toContain(key.replaceAll('_', ' '))
    }
    expect(checkLabel('something_new')).toBe('Safety check')
  })
})

describe('confirmLabel and actionTitle', () => {
  it('matches the backend commands', () => {
    expect(confirmLabel('on', null)).toBe('Yes, turn it on')
    expect(confirmLabel('off', null)).toBe('Yes, turn it off')
    expect(confirmLabel('set_level', 60)).toBe('Yes, set it to 60%')
    expect(confirmLabel('schedule', null)).toBe('Yes, schedule it')
    expect(confirmLabel(null, null)).toBe('Yes, go ahead')
  })

  it('titles the action in plain words', () => {
    expect(actionTitle('off', 'water_heater', null)).toBe('Turn off water heater')
    expect(actionTitle('set_level', 'ev_charger', 59.6)).toBe('Set ev charger to 60%')
    expect(actionTitle(null, null, null)).toBe('Change device')
  })
})

describe('countdown', () => {
  const now = Date.parse('2026-12-04T10:00:00Z')

  it('counts down to the server deadline', () => {
    expect(remainingMs('2026-12-04T10:01:30Z', now)).toBe(90_000)
    expect(remainingMs('2026-12-04T09:59:00Z', now)).toBe(0)
    expect(remainingMs(null, now)).toBe(0)
    expect(remainingMs('not a date', now)).toBe(0)
  })

  it('maps the remaining time onto the window, clamped', () => {
    expect(remainingFraction(30_000, 60_000)).toBe(0.5)
    expect(remainingFraction(90_000, 60_000)).toBe(1)
    expect(remainingFraction(10, 0)).toBe(0)
  })
})
