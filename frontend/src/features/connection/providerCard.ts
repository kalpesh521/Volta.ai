import type { ConnectorProvider } from '@/api/endpoints/connectors'

export type ProviderKind = 'cloud' | 'local' | 'push'

export type ProviderCard = {
  id: string
  /** The brand on its own, e.g. "SolarEdge" from "SolarEdge (Monitoring API)". */
  name: string
  /** One or two letters for the brand tile. */
  initials: string
  kind: ProviderKind
  /** How it connects, in the user's words. */
  how: string
  /** How fresh the numbers will be. */
  cadence: string
  available: boolean
}

const HOW: Record<ProviderKind, string> = {
  cloud: 'Sign in with your monitoring account',
  local: 'Reads the inverter on your home network',
  push: 'Any device sends readings to a private link',
}

const kindOf = (p: ConnectorProvider): ProviderKind =>
  !p.supports_polling ? 'push' : /\blocal\b/i.test(p.label) ? 'local' : 'cloud'

const cadenceOf = (p: ConnectorProvider, kind: ProviderKind): string => {
  if (kind === 'push') return 'Instant'
  const minutes = Math.max(1, Math.round(p.min_poll_interval_s / 60))
  return p.min_poll_interval_s < 60 ? 'Every few seconds' : `Every ${minutes} min`
}

/** Card wording for one provider: brand, how it connects and how often it updates. */
export function providerCard(p: ConnectorProvider): ProviderCard {
  const name = p.label.replace(/\s*\(.*\)\s*$/, '').trim() || p.label
  const kind = kindOf(p)
  const words = name.split(/\s+/)
  const capitals = name.match(/[A-Z]/g) ?? []
  const initials = (
    words.length > 1
      ? words[0]![0]! + words[1]![0]!
      : capitals.length >= 2
        ? capitals[0]! + capitals[1]!
        : name.slice(0, 2)
  ).toUpperCase()
  return {
    id: p.provider,
    name,
    initials,
    kind,
    // A brand that can't be connected yet has no method to describe; say so instead of guessing one.
    how: p.available ? HOW[kind] : 'Not available yet. Use Webhook to send readings for now.',
    cadence: cadenceOf(p, kind),
    available: p.available,
  }
}

/** Ready-to-connect providers first, then "coming soon", each group in catalogue order. */
export const providerCards = (list: readonly ConnectorProvider[]): ProviderCard[] =>
  [...list.filter((p) => p.available), ...list.filter((p) => !p.available)].map(providerCard)
