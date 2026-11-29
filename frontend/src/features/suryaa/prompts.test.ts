import { describe, expect, it } from 'vitest'
import { ALL_PROMPTS, presumesBattery, presumesGrid, promptFits, suggestedPrompts } from './prompts'

describe('suggestedPrompts', () => {
  it('never offers an off-grid home grid, import, savings or tariff questions', () => {
    const prompts = suggestedPrompts('off_grid', 10)
    expect(prompts.some(presumesGrid)).toBe(false)
    expect(prompts).toContain('Will my battery last tonight?')
    expect(prompts).toContain('When will my battery be full?')
    expect(prompts).not.toContain('How much did I save this week?')
  })

  it('never offers battery questions to an on-grid home without a battery', () => {
    expect(suggestedPrompts('on_grid', 10).some(presumesBattery)).toBe(false)
    expect(suggestedPrompts('on_grid')).toContain('How much did I save this week?')
  })

  it('offers both kinds to a hybrid home', () => {
    const prompts = suggestedPrompts('hybrid')
    expect(prompts.some(presumesBattery)).toBe(true)
    expect(prompts.some(presumesGrid)).toBe(true)
  })

  it('only system-neutral questions while the system type is unknown', () => {
    const prompts = suggestedPrompts(null, 10)
    expect(prompts.length).toBeGreaterThan(0)
    expect(prompts.some((p) => presumesGrid(p) || presumesBattery(p))).toBe(false)
  })

  it('keeps the chip row short and every selection fits its home', () => {
    for (const kind of ['off_grid', 'on_grid', 'hybrid', null] as const) {
      expect(suggestedPrompts(kind).length).toBeLessThanOrEqual(4)
      for (const p of suggestedPrompts(kind, 10)) expect(promptFits(p, kind)).toBe(true)
    }
    expect(new Set(ALL_PROMPTS).size).toBe(ALL_PROMPTS.length)
  })
})
