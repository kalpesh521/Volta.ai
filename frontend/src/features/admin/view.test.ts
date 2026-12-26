import { describe, expect, it } from 'vitest'
import { ApiError } from '@/api/errors'
import { adminAccessOnError, budgetEntries, flagLabel, formatValue, humanKey } from './view'

describe('adminAccessOnError', () => {
  it('redirects only when the server says not signed in or not an admin', () => {
    expect(adminAccessOnError(new ApiError(401, 'invalid_token', 'x'))).toBe('redirect')
    expect(adminAccessOnError(new ApiError(403, 'forbidden', 'x'))).toBe('redirect')
  })

  it('stays on the page (degraded) for outages and unknown errors', () => {
    expect(adminAccessOnError(new ApiError(0, 'network_error', 'x'))).toBe('degraded')
    expect(adminAccessOnError(new ApiError(503, 'flag_store_unavailable', 'x'))).toBe('degraded')
    expect(adminAccessOnError(new ApiError(500, 'error', 'x'))).toBe('degraded')
    expect(adminAccessOnError(new Error('boom'))).toBe('degraded')
  })
})

describe('flagLabel', () => {
  it('names known and agent flags in plain words', () => {
    expect(flagLabel('ai.llm.enabled')).toBe('AI model calls')
    expect(flagLabel('ai.agent.bill_tariff.enabled')).toBe('Agent: bill tariff')
    expect(flagLabel('something.else')).toBe('something.else')
  })
})

describe('formatValue', () => {
  it('formats nested settings in full instead of truncating JSON', () => {
    const value = { free: 50000, plus: 200000, notes: 'a long explanatory string that is longer than 24 chars' }
    const text = formatValue(value)
    expect(text).toBe('free: 50,000 · plus: 2,00,000 · notes: a long explanatory string that is longer than 24 chars')
  })

  it('formats scalars', () => {
    expect(formatValue(true)).toBe('yes')
    expect(formatValue(null)).toBe('—')
    expect(formatValue(['a', 1])).toBe('a, 1')
  })

  it('humanises keys', () => {
    expect(humanKey('daily_tokens')).toBe('Daily tokens')
  })
})

describe('budgetEntries', () => {
  const budget = { enabled: true, daily_tokens: { free: 30000, plus: 200000 }, monthly_tokens: 600000 }

  it('shows one limit, never a plan name, while plan tiers are hidden', () => {
    const rows = budgetEntries(budget, false)
    expect(rows).toEqual([
      ['enabled', true],
      ['daily_tokens', 30000],
      ['monthly_tokens', 600000],
    ])
    expect(JSON.stringify(rows)).not.toContain('plus')
  })

  it('keeps the per-tier limits when plan tiers are on', () => {
    expect(budgetEntries(budget, true)).toEqual(Object.entries(budget))
  })
})
