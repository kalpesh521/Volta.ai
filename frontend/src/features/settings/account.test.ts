import { describe, expect, it } from 'vitest'
import { chatSavingSwitch, deletionPayload, nameError, passwordChangeError } from './account'

describe('nameError', () => {
  it('needs a non-blank name under the limit', () => {
    expect(nameError('  ')).toBe('Enter your name.')
    expect(nameError('x'.repeat(101))).toMatch(/under 100/)
    expect(nameError(' Priya ')).toBeNull()
  })
})

describe('passwordChangeError', () => {
  const ok = { current: 'OldPass123', next: 'NewPass456', confirm: 'NewPass456' }

  it('accepts a valid change', () => {
    expect(passwordChangeError(ok)).toBeNull()
  })

  it('rejects each broken case', () => {
    expect(passwordChangeError({ ...ok, current: '' })).toMatch(/current password/)
    expect(passwordChangeError({ ...ok, next: 'short', confirm: 'short' })).toMatch(/at least 8/)
    expect(passwordChangeError({ ...ok, next: 'OldPass123', confirm: 'OldPass123' })).toMatch(/different/)
    expect(passwordChangeError({ ...ok, confirm: 'NewPass457' })).toMatch(/don’t match/)
  })
})

describe('deletionPayload', () => {
  it('sends the password for a password account', () => {
    const user = { email: 'a@example.com', has_password: true }
    expect(deletionPayload(user, '')).toBeNull()
    expect(deletionPayload(user, 'secret')).toEqual({ password: 'secret' })
  })

  it('needs the exact email for a Google-only account', () => {
    const user = { email: 'Meera@Example.com', has_password: false }
    expect(deletionPayload(user, 'meera@example')).toBeNull()
    expect(deletionPayload(user, ' meera@example.com ')).toEqual({ confirm_email: 'meera@example.com' })
  })
})

describe('chatSavingSwitch', () => {
  it('follows the saved choice when the server keeps history', () => {
    expect(chatSavingSwitch({ save_chats: true, available: true }, false)).toEqual({
      checked: true,
      locked: false,
      serverOff: false,
    })
    expect(chatSavingSwitch({ save_chats: false, available: true }, false).checked).toBe(false)
  })

  it('locks while saving or before settings load', () => {
    expect(chatSavingSwitch({ save_chats: true, available: true }, true).locked).toBe(true)
    expect(chatSavingSwitch(undefined, false)).toEqual({ checked: false, locked: true, serverOff: false })
  })

  it('shows off and locked when the server keeps no history', () => {
    expect(chatSavingSwitch({ save_chats: true, available: false }, false)).toEqual({
      checked: false,
      locked: true,
      serverOff: true,
    })
  })
})
