import { describe, expect, it } from 'vitest'
import { plainDashes } from './plainText'

describe('plainDashes', () => {
  it('turns a dash between words into a comma', () => {
    expect(plainDashes('Yes — now is a good time; solar can cover it.')).toBe(
      'Yes, now is a good time; solar can cover it.',
    )
    expect(plainDashes('Idle—not charging')).toBe('Idle, not charging')
  })

  it('reads numeric ranges as "to"', () => {
    expect(plainDashes('Peak is 18:00–22:00 on weekdays')).toBe('Peak is 18:00 to 22:00 on weekdays')
    expect(plainDashes('Keep 5 – 50% in reserve')).toBe('Keep 5 to 50% in reserve')
  })

  it('drops a dash at either end or before punctuation', () => {
    expect(plainDashes('— Battery is full —')).toBe('Battery is full')
    expect(plainDashes('Solar is strong —.')).toBe('Solar is strong.')
  })

  it('leaves text without dashes, and a lone placeholder dash, untouched', () => {
    expect(plainDashes('No dashes here - just a hyphen.')).toBe('No dashes here - just a hyphen.')
    expect(plainDashes('—')).toBe('—')
  })
})
