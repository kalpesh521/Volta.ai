import { describe, expect, it } from 'vitest'
import { buildRule, DEFAULT_DRAFT, describeDraft, parseSentence } from './ruleBuilder'

const devices = [
  { id: 'water_heater', name: 'Water heater' },
  { id: 'ev_charger', name: 'EV charger' },
]

describe('rule builder', () => {
  it('builds a valid DSL rule with an all() trigger when sun is required', () => {
    const rule = buildRule({ ...DEFAULT_DRAFT, device: 'water_heater' }, 'x1')
    expect(rule.id).toBe('solar-surplus-geyser-x1')
    expect(rule.trigger).toEqual({
      kind: 'all',
      conditions: [
        { kind: 'compare', metric: 'battery.soc_percent', op: '>', value: 80 },
        { kind: 'compare', metric: 'solar.power_kw', op: '>=', value: 2 },
      ],
    })
    expect(rule.actions[0]).toEqual({
      kind: 'propose_device_action',
      action: 'turn_on',
      device: 'water_heater',
      duration_minutes: 30,
    })
    expect(rule.max_fires_per_day).toBe(1)
  })

  it('uses a single compare and no duration for turn-off rules', () => {
    const rule = buildRule(
      { ...DEFAULT_DRAFT, requireSun: false, action: 'turn_off', device: 'ev_charger' },
      'x2',
    )
    expect(rule.trigger).toEqual({ kind: 'compare', metric: 'battery.soc_percent', op: '>', value: 80 })
    expect(rule.actions[0]).not.toHaveProperty('duration_minutes')
  })

  it('parses the plain-language sentence into the draft', () => {
    const draft = parseSentence(
      'When the battery is above 85% and it’s sunny, run the geyser for 45 minutes.',
      DEFAULT_DRAFT,
      devices,
    )
    expect(draft).toMatchObject({
      socAbove: 85,
      requireSun: true,
      durationMinutes: 45,
      action: 'turn_on',
      device: 'water_heater',
    })
    expect(describeDraft(draft, 'Water heater')).toContain('turn on the water heater for 45 minutes')
  })
})
