import { describe, expect, it } from 'vitest'
import type { ConnectorProvider } from '@/api/endpoints/connectors'
import {
  capabilityRows,
  testSuccessText,
  connectionRequest,
  isDemoConnection,
  needsReconnect,
  providerForBrand,
  reconnectMessage,
  sourceChip,
  updatedAgo,
} from './view'

const provider = (id: string, label: string, over: Partial<ConnectorProvider> = {}): ConnectorProvider => ({
  provider: id,
  label,
  fields: [
    { name: 'site_id', label: 'Site ID', secret: false, help: null },
    { name: 'api_key', label: 'API key', secret: true, help: 'From the monitoring portal' },
  ],
  min_poll_interval_s: 300,
  supports_polling: true,
  available: true,
  note: null,
  ...over,
})

const PROVIDERS = [
  provider('solaredge', 'SolarEdge'),
  provider('fronius', 'Fronius'),
  provider('growatt', 'Growatt', { available: false, note: 'Coming soon' }),
  provider('huawei', 'Huawei FusionSolar', { available: false, note: 'Needs a northbound account' }),
  provider('webhook', 'Generic webhook', { fields: [] }),
]

describe('providerForBrand', () => {
  it('maps the onboarding brand to its provider, including unavailable ones (their note is shown)', () => {
    expect(providerForBrand('SolarEdge', PROVIDERS)?.provider).toBe('solaredge')
    expect(providerForBrand('Fronius', PROVIDERS)?.provider).toBe('fronius')
    expect(providerForBrand('Huawei FusionSolar', PROVIDERS)?.provider).toBe('huawei')
    expect(providerForBrand('Growatt', PROVIDERS)?.available).toBe(false)
  })

  it('preselects nothing for "Other" or no brand', () => {
    expect(providerForBrand('Other', PROVIDERS)).toBeNull()
    expect(providerForBrand(undefined, PROVIDERS)).toBeNull()
    expect(providerForBrand('Enphase', PROVIDERS)).toBeNull()
  })
})

describe('connectionRequest', () => {
  it('leaves out an empty optional field without calling it missing', () => {
    const growatt = {
      provider: 'growatt',
      label: 'Growatt',
      min_poll_interval_s: 360,
      supports_polling: true,
      available: true,
      note: null,
      fields: [
        { name: 'token', label: 'API token', secret: true, help: null, required: true },
        { name: 'plant_id', label: 'Plant ID', secret: false, help: null, required: false },
      ],
    }
    expect(connectionRequest(growatt, { token: 't', plant_id: ' ' })).toEqual({
      ok: true,
      body: { provider: 'growatt', credentials: { token: 't' } },
    })
    expect(connectionRequest(growatt, { plant_id: '7' })).toEqual({ ok: false, missing: ['API token'] })
  })

  it('sends only the chosen provider’s fields, trimmed', () => {
    const result = connectionRequest(PROVIDERS[0]!, { site_id: ' 123 ', api_key: 'k', other: 'leak' })
    expect(result).toEqual({
      ok: true,
      body: { provider: 'solaredge', credentials: { site_id: '123', api_key: 'k' } },
    })
  })

  it('lists every empty field by label', () => {
    expect(connectionRequest(PROVIDERS[0]!, { site_id: '  ' })).toEqual({
      ok: false,
      missing: ['Site ID', 'API key'],
    })
  })

  it('accepts a provider without credentials (webhook)', () => {
    expect(connectionRequest(PROVIDERS[4]!, {})).toEqual({
      ok: true,
      body: { provider: 'webhook', credentials: {} },
    })
  })
})

describe('capabilityRows', () => {
  it('lists every capability with whether the inverter reports it', () => {
    const rows = capabilityRows({
      solar: true,
      load: true,
      grid: true,
      battery_power: true,
      battery_soc: false,
      battery_soh: false,
      lifetime_counters: true,
      grid_voltage: false,
    })
    expect(rows.map((r) => `${r.label}:${r.reported}`)).toEqual([
      'Solar:true',
      'Home use:true',
      'Grid:true',
      'Battery power:true',
      'Battery level:false',
      'Battery health:false',
      'Lifetime totals:true',
      'Grid voltage:false',
    ])
    expect(capabilityRows(null)).toEqual([])
  })

  it('calls a missing load, grid or battery power estimated, and the rest not reported', () => {
    const rows = capabilityRows({
      solar: true,
      load: false,
      grid: false,
      battery_power: false,
      battery_soc: false,
      battery_soh: false,
      lifetime_counters: false,
      grid_voltage: false,
    })
    expect(Object.fromEntries(rows.map((r) => [r.key, r.status]))).toEqual({
      solar: 'reported',
      load: 'estimated',
      grid: 'estimated',
      battery_power: 'estimated',
      battery_soc: 'missing',
      battery_soh: 'missing',
      lifetime_counters: 'missing',
      grid_voltage: 'missing',
    })
  })
})

describe('testSuccessText', () => {
  it('only claims to list what the inverter reports when there are capabilities', () => {
    expect(testSuccessText('solaredge', { solar: true })).toBe(
      'Connected. Here is what your inverter reports',
    )
    expect(testSuccessText('webhook', null)).toMatch(/^Ready\. Save to get your private webhook address/)
    expect(testSuccessText('fronius', null)).not.toMatch(/here is what/)
  })
})

describe('connection status', () => {
  it('treats the simulator / not connected as demo data', () => {
    expect(isDemoConnection({ provider: 'simulator', status: 'not_connected' })).toBe(true)
    expect(isDemoConnection(undefined)).toBe(true)
    expect(isDemoConnection({ provider: 'solaredge', status: 'active' })).toBe(false)
    expect(isDemoConnection({ provider: 'solaredge', status: 'auth_failed' })).toBe(false)
  })

  it('asks to reconnect only after an error or a rejected sign-in', () => {
    expect(['error', 'auth_failed'].map((s) => needsReconnect(s as never))).toEqual([true, true])
    expect(['active', 'paused', 'not_connected'].map((s) => needsReconnect(s as never))).toEqual([
      false,
      false,
      false,
    ])
    expect(reconnectMessage({ status: 'auth_failed', label: 'SolarEdge' })).toMatch(/SolarEdge rejected/)
    expect(reconnectMessage({ status: 'active', label: 'SolarEdge' })).toBeNull()
  })

  it('says how long ago the last update was', () => {
    const now = Date.parse('2026-12-19T10:00:00Z')
    expect(updatedAgo('2026-12-19T09:58:00Z', now)).toBe('2 min ago')
    expect(updatedAgo('2026-12-19T09:58:00', now)).toBe('2 min ago') // zone-less = UTC
    expect(updatedAgo(null, now)).toBeNull()
    expect(updatedAgo('garbage', now)).toBeNull()
  })
})

describe('sourceChip', () => {
  const now = Date.parse('2026-12-19T10:00:00Z')
  const reading = (data_source: string) => ({ data_source, timestamp: '2026-12-19T09:59:30Z' })

  it('is "Demo data" for the simulator', () => {
    expect(sourceChip(reading('simulator'), null, now)).toEqual({ kind: 'demo' })
  })

  it('names the connection’s label and the reading’s age for a real inverter', () => {
    expect(
      sourceChip(reading('solaredge'), { label: 'SolarEdge SE5000', provider: 'solaredge' }, now),
    ).toEqual({
      kind: 'live',
      text: 'Live from SolarEdge SE5000 · updated 30 s ago',
    })
  })

  it('falls back to the source name while the connection is loading', () => {
    expect(sourceChip(reading('fronius'), undefined, now)).toEqual({
      kind: 'live',
      text: 'Live from Fronius · updated 30 s ago',
    })
  })

  it('shows nothing before the first reading', () => {
    expect(sourceChip(undefined, undefined, now)).toBeNull()
  })
})
