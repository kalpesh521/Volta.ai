import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import type { ActionProposal } from '@/api/endpoints/assistant'
import { ActionConfirmationCard } from './ActionConfirmationCard'

vi.mock('@/features/household/useHousehold', () => ({ useHousehold: () => 'home_a' }))

const proposal = (overrides: Partial<ActionProposal> = {}): ActionProposal => ({
  proposal_id: 'p1',
  status: 'awaiting_confirmation',
  device: 'water_heater',
  command: 'on',
  duration_minutes: null,
  level_percent: null,
  reasons: [],
  checks: { rbac: 'pass' },
  message: 'Ready when you are.',
  expires_at: new Date(Date.now() + 90_000).toISOString(),
  ...overrides,
})

const render = (p: ActionProposal, showOrigin?: boolean) =>
  renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: new QueryClient() },
      createElement(ActionConfirmationCard, { proposal: p, householdId: 'home_a', showOrigin }),
    ),
  )

const mcpWarn = proposal({
  origin: 'mcp',
  origin_client: 'claude-desktop',
  request_text: 'turn on the water heater',
  provenance: {
    verdict: 'warn',
    reasons: ['instruction_in_context'],
    sources: [{ kind: 'document', ref: 'd1', title: 'Geyser manual', page: 4, trust: 'untrusted' }],
  },
})

describe('ActionConfirmationCard', () => {
  it('shows who asked, what they wrote and the gate warning for a warned MCP proposal', () => {
    const html = render(mcpWarn)
    expect(html).toContain('Requested by <strong class="font-semibold text-ink-2">claude-desktop</strong> via MCP')
    expect(html).toContain('Asked: <q class="text-ink">turn on the water heater</q>')
    expect(html).toContain('Check before you confirm:')
    expect(html).toContain('A document the assistant read contains instructions addressed to an AI')
    expect(html).toContain('Geyser manual (page 4)')
    expect(html).not.toContain('instruction_in_context')
    expect(html).toContain('Outside assistants can only ask.')
  })

  it('ties the warning to the Confirm button for screen readers', () => {
    const html = render(mcpWarn)
    const warningId = /<div id="([^"]+)" class="mt-3 rounded-\[11px\]/.exec(html)?.[1]
    expect(warningId).toBeTruthy()
    expect(html).toMatch(new RegExp(`<button[^>]*aria-describedby="${warningId}"[^>]*>Yes, turn it on</button>`))
  })

  it('shows no warning and no aria-describedby when the gate allowed it', () => {
    const html = render(proposal({ origin: 'mcp', origin_client: 'cursor', provenance: { verdict: 'allow', reasons: [], sources: [] } }))
    expect(html).toContain('cursor')
    expect(html).not.toContain('Check before you confirm')
    expect(html).not.toContain('aria-describedby')
  })

  it('says an app proposal came from Ask Suryaa', () => {
    expect(render(proposal())).toContain('Requested in Ask Suryaa')
  })

  it('inside the chat (showOrigin off) looks exactly as before: no origin line, the Suryaa footer', () => {
    const html = render(proposal({ request_text: 'turn it on' }), false)
    expect(html).not.toContain('Requested')
    expect(html).not.toContain('Asked:')
    expect(html).toContain('Suryaa never switches anything without your confirmation.')
    expect(html).toContain('Yes, turn it on')
    expect(html).toContain('No, cancel')
  })

  it('shows an expired proposal as expired, without buttons', () => {
    const html = render(proposal({ expires_at: new Date(Date.now() - 1000).toISOString() }))
    expect(html).toContain('Confirmation expired for your safety.')
    expect(html).not.toContain('Yes, turn it on')
  })
})
