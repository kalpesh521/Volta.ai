import { describe, expect, it } from 'vitest'
import { loginSchema, passwordStrength, registerSchema, resetSchema } from './schemas'

describe('auth schemas', () => {
  it('validates login input', () => {
    expect(loginSchema.safeParse({ email: 'a@b.co', password: 'x', remember: true }).success).toBe(true)
    expect(loginSchema.safeParse({ email: 'nope', password: '', remember: false }).success).toBe(false)
  })

  it('requires terms and an 8+ char password on register', () => {
    expect(
      registerSchema.safeParse({ name: 'A', email: 'a@b.co', password: 'short', terms: true }).success,
    ).toBe(false)
    expect(
      registerSchema.safeParse({ name: 'A', email: 'a@b.co', password: 'longenough', terms: false }).success,
    ).toBe(false)
    expect(
      registerSchema.safeParse({ name: 'A', email: 'a@b.co', password: 'longenough', terms: true }).success,
    ).toBe(true)
  })

  it('requires matching passwords on reset', () => {
    expect(resetSchema.safeParse({ password: 'longenough', confirm: 'different' }).success).toBe(false)
  })

  it('scores password strength', () => {
    expect(passwordStrength('abc').level).toBe(0)
    expect(passwordStrength('Sunshine#2026!').label).toBe('Strong')
  })
})
