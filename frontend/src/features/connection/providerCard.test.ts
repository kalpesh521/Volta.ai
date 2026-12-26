import { describe, expect, it } from 'vitest'
import type { ConnectorProvider } from '@/api/endpoints/connectors'
import { providerCard, providerCards } from './providerCard'

const base: ConnectorProvider = {
  provider: 'solaredge',
  label: 'SolarEdge (Monitoring API)',
  fields: [],
  min_poll_interval_s: 600,
  supports_polling: true,
  available: true,
  note: null,
}

describe('providerCard', () => {
  it('splits the brand from the API name and says how it connects', () => {
    expect(providerCard(base)).toMatchObject({
      name: 'SolarEdge',
      initials: 'SE',
      kind: 'cloud',
      how: 'Sign in with your monitoring account',
      cadence: 'Every 10 min',
    })
  })

  it('knows a local inverter and a push webhook', () => {
    const fronius = providerCard({
      ...base,
      provider: 'fronius',
      label: 'Fronius (local Solar API)',
      min_poll_interval_s: 10,
    })
    expect(fronius).toMatchObject({ kind: 'local', cadence: 'Every few seconds' })
    const webhook = providerCard({
      ...base,
      provider: 'webhook',
      label: 'Webhook (push)',
      supports_polling: false,
    })
    expect(webhook).toMatchObject({
      name: 'Webhook',
      kind: 'push',
      cadence: 'Instant',
    })
  })

  it('uses two initials for a two-word brand and lists coming-soon brands last', () => {
    const huawei = { ...base, provider: 'huawei', label: 'Huawei FusionSolar', available: false }
    expect(providerCard(huawei)).toMatchObject({
      initials: 'HF',
      how: 'Not available yet. Use Webhook to send readings for now.',
    })
    expect(providerCards([huawei, base]).map((c) => c.id)).toEqual(['solaredge', 'huawei'])
  })
})
