import { describe, expect, it } from 'vitest'
import { WIZARD_DEFAULTS, wizardSchema } from './wizardSchema'

const withLoad = (sanctioned_load_kw: number) => wizardSchema.safeParse({ ...WIZARD_DEFAULTS, sanctioned_load_kw })

describe('wizard schema: sanctioned load', () => {
  it('accepts the API range 1–100 kW', () => {
    expect(withLoad(1).success).toBe(true)
    expect(withLoad(2.5).success).toBe(true)
    expect(withLoad(100).success).toBe(true)
  })

  it('rejects values the API would refuse, with a helpful message', () => {
    const low = withLoad(0.5)
    const high = withLoad(101)
    expect(low.success).toBe(false)
    expect(high.success).toBe(false)
    expect(low.error?.issues[0]?.message).toMatch(/at least 1 kW/)
    expect(high.error?.issues[0]?.message).toMatch(/100 kW/)
  })

  it('asks for the value when the field is left empty', () => {
    const empty = withLoad(Number.NaN)
    expect(empty.success).toBe(false)
    expect(empty.error?.issues[0]?.message).toMatch(/electricity bill/)
  })
})
