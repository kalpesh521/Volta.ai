import { describe, expect, it } from 'vitest'
import {
  availableTriggers,
  buildRule,
  buildTrigger,
  DEFAULT_DRAFT,
  describeDraft,
  describeTrigger,
  draftName,
  generatedName,
  surplusKw,
  systemKind,
  usesBatteryLevel,
  type BuilderDevice,
  type HomeSystem,
  type RuleDraft,
} from './ruleBuilder'

const HEATER: BuilderDevice = { id: 'dev_water_heater', name: 'Water heater', type: 'water_heater', ratedKw: 2, critical: false }
const ON_GRID: HomeSystem = { kind: 'on_grid', batteryReserve: 0 }
const HYBRID: HomeSystem = { kind: 'hybrid', batteryReserve: 20 }
const OFF_GRID: HomeSystem = { kind: 'off_grid', batteryReserve: 30 }
const draft = (over: Partial<RuleDraft> = {}): RuleDraft => ({ ...DEFAULT_DRAFT, device: HEATER.id, ...over })

describe('systemKind', () => {
  it('reads the onboarding system type, and a home without a battery is on-grid', () => {
    expect(systemKind('On-grid', false)).toBe('on_grid')
    expect(systemKind('Hybrid', true)).toBe('hybrid')
    expect(systemKind('Off-grid', true)).toBe('off_grid')
    expect(systemKind('Hybrid', false)).toBe('on_grid')
    expect(systemKind('on_grid', true)).toBe('on_grid')
    expect(systemKind(null, true)).toBe('hybrid')
  })

  it('offers battery triggers only to battery homes', () => {
    expect(availableTriggers('on_grid')).toEqual(['surplus'])
    expect(availableTriggers('off_grid')).toContain('battery_below')
  })
})

describe('buildTrigger', () => {
  it('on-grid: grid export at least the device rated power, no battery metric', () => {
    expect(buildTrigger(draft(), ON_GRID, HEATER)).toEqual({
      kind: 'compare',
      metric: 'grid.export_kw',
      op: '>=',
      value: 2,
    })
  })

  it('on-grid: a battery trigger falls back to surplus because the server would refuse it', () => {
    const trigger = buildTrigger(draft({ trigger: 'battery_below', socThreshold: 30 }), ON_GRID, HEATER)
    expect(JSON.stringify(trigger)).not.toContain('battery')
  })

  it('hybrid: export plus battery charging and the battery floor', () => {
    expect(buildTrigger(draft({ socFloor: 40 }), HYBRID, HEATER)).toEqual({
      kind: 'all',
      conditions: [
        { kind: 'compare', metric: 'surplus.export_and_charge_kw', op: '>=', value: 2 },
        { kind: 'compare', metric: 'battery.soc_percent', op: '>=', value: 40 },
      ],
    })
  })

  it('off-grid: solar minus load and the battery floor', () => {
    const trigger = buildTrigger(draft({ socFloor: 50 }), OFF_GRID, { ...HEATER, ratedKw: 1.234 })
    expect(trigger).toEqual({
      kind: 'all',
      conditions: [
        { kind: 'compare', metric: 'surplus.solar_minus_load_kw', op: '>=', value: 1.23 },
        { kind: 'compare', metric: 'battery.soc_percent', op: '>=', value: 50 },
      ],
    })
  })

  it('battery triggers compare the state of charge', () => {
    expect(buildTrigger(draft({ trigger: 'battery_below', socThreshold: 25 }), HYBRID, HEATER)).toEqual({
      kind: 'compare',
      metric: 'battery.soc_percent',
      op: '<=',
      value: 25,
    })
    expect(buildTrigger(draft({ trigger: 'battery_above', socThreshold: 90 }), OFF_GRID, HEATER)).toMatchObject({
      op: '>=',
      value: 90,
    })
  })

  it('never uses a 0 kW threshold (it would always be true)', () => {
    expect(surplusKw({ ...HEATER, ratedKw: 0 })).toBe(0.1)
    expect(surplusKw(undefined)).toBe(0.1)
  })
})

describe('buildRule', () => {
  it('carries hold time, cooldown, window, timezone and a duration only for turn-on', () => {
    const rule = buildRule(
      draft({ forMinutes: 5, cooldownMinutes: 60, window: { start: '10:00', end: '14:00' } }),
      HYBRID,
      HEATER,
      'x1',
      'Asia/Kolkata',
    )
    expect(rule).toMatchObject({
      name: 'Water heater on with spare solar',
      id: 'water-heater-on-with-spare-solar-x1',
      for_seconds: 300,
      cooldown_seconds: 3600,
      max_fires_per_day: 1,
      timezone: 'Asia/Kolkata',
      schedule: { windows: [{ start: '10:00', end: '14:00' }] },
    })
    expect(rule.actions[0]).toEqual({
      kind: 'propose_device_action',
      action: 'turn_on',
      device: 'dev_water_heater',
      duration_minutes: 30,
    })
    const off = buildRule(draft({ action: 'turn_off', trigger: 'battery_below' }), HYBRID, HEATER, 'x2')
    expect(off.actions[0]).not.toHaveProperty('duration_minutes')
    expect(off).not.toHaveProperty('schedule')
  })

  it('defaults to a 5 minute hold and a 60 minute cooldown', () => {
    const rule = buildRule(draft(), ON_GRID, HEATER, 'x')
    expect(rule.for_seconds).toBe(300)
    expect(rule.cooldown_seconds).toBe(3600)
  })
})

describe('names', () => {
  it('generates a name from the draft until the user types one', () => {
    expect(generatedName(draft({ trigger: 'battery_below', socThreshold: 30, action: 'turn_off' }), 'Pump')).toBe(
      'Pump off when below 30% battery',
    )
    expect(draftName(draft(), 'EV charger')).toBe('EV charger on with spare solar')
    expect(draftName(draft({ name: 'My geyser rule', nameEdited: true }), 'Water heater')).toBe('My geyser rule')
    expect(draftName(draft({ name: '   ', nameEdited: true }), 'Water heater')).toBe('Water heater on with spare solar')
  })

  it('strips characters the server refuses in a name', () => {
    expect(draftName(draft({ name: 'Geyser <b>"now"</b>\n', nameEdited: true }), undefined)).toBe('Geyser bnow/b')
  })
})

describe('describeDraft', () => {
  it('says what the rule watches per system type and that nothing switches without confirmation', () => {
    expect(describeDraft(draft(), ON_GRID, HEATER)).toContain('exporting at least 2 kW to the grid for 5 minutes')
    expect(describeDraft(draft({ socFloor: 40 }), HYBRID, HEATER)).toContain('battery is at 40% or more')
    expect(describeDraft(draft(), OFF_GRID, HEATER)).toContain("solar exceeds your home's use by at least 2 kW")
    const text = describeDraft(draft({ window: { start: '10:00', end: '14:00' } }), HYBRID, HEATER)
    expect(text).toContain('between 10:00 and 14:00')
    expect(text).toContain('Nothing switches until you confirm')
    expect(text).toContain('not again within 60 minutes')
  })
})

describe('a battery home whose inverter does not report the battery level', () => {
  const NO_LEVEL: HomeSystem = { ...HYBRID, socReported: false }

  it('offers only the spare-solar trigger', () => {
    expect(availableTriggers('hybrid', false)).toEqual(['surplus'])
    expect(availableTriggers('hybrid')).toEqual(['surplus', 'battery_above', 'battery_below'])
    expect(usesBatteryLevel(NO_LEVEL)).toBe(false)
  })

  it('never builds a rule on the battery level, even from a battery draft', () => {
    const trigger = buildTrigger(draft({ trigger: 'battery_above' }), NO_LEVEL, HEATER)
    expect(JSON.stringify(trigger)).not.toContain('battery.soc_percent')
    expect(trigger).toEqual({ kind: 'compare', metric: 'surplus.export_and_charge_kw', op: '>=', value: 2 })
    expect(describeTrigger(draft(), NO_LEVEL, HEATER)).not.toMatch(/battery is at/)
  })
})
