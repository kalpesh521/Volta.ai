import { describe, expect, it } from 'vitest'
import { parseTelemetry } from './liveSocket'

const live = { timestamp: '2026-11-29T06:30:00Z', solar: { power_kw: 1 } }

describe('parseTelemetry', () => {
  it('returns the live payload of a telemetry frame, stale snapshots included', () => {
    expect(parseTelemetry(JSON.stringify({ type: 'telemetry', live }))).toEqual(live)
    expect(parseTelemetry(JSON.stringify({ type: 'telemetry', snapshot: true, stale: true, live }))).toEqual(live)
  })

  it('ignores pings, errors, malformed JSON and frames without a usable reading', () => {
    expect(parseTelemetry(JSON.stringify({ type: 'ping' }))).toBeNull()
    expect(parseTelemetry(JSON.stringify({ type: 'error', code: 'invalid_token' }))).toBeNull()
    expect(parseTelemetry('{not json')).toBeNull()
    expect(parseTelemetry('null')).toBeNull()
    expect(parseTelemetry(JSON.stringify({ type: 'telemetry', live: { solar: {} } }))).toBeNull()
    expect(parseTelemetry(undefined)).toBeNull()
  })
})
