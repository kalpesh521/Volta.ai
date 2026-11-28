import { describe, expect, it } from 'vitest'
import { safeNext } from './navigation'

describe('safeNext', () => {
  it('only allows same-origin relative redirects', () => {
    expect(safeNext('/app/bills')).toBe('/app/bills')
    expect(safeNext('//evil.example')).toBe('/app')
    expect(safeNext('https://evil.example')).toBe('/app')
    expect(safeNext(null)).toBe('/app')
  })
})
