import { describe, expect, it } from 'vitest'
import type { ActionProposal, ActionProvenance } from '@/api/endpoints/assistant'
import {
  UNKNOWN_REASON_TEXT,
  effectiveStatus,
  mergePending,
  originParts,
  originShort,
  originText,
  pendingLabel,
  proposalTime,
  provenanceWarning,
  reasonText,
  requestQuote,
  sourceLabel,
  statusBadge,
} from './proposalView'

const proposal = (overrides: Partial<ActionProposal> = {}): ActionProposal => ({
  proposal_id: 'p1',
  status: 'awaiting_confirmation',
  device: 'water_heater',
  command: 'on',
  duration_minutes: null,
  level_percent: null,
  reasons: [],
  checks: {},
  message: 'Confirm to continue.',
  expires_at: '2026-12-19T10:02:00Z',
  ...overrides,
})

const warn = (overrides: Partial<ActionProvenance> = {}): ActionProvenance => ({
  verdict: 'warn',
  reasons: ['document_mentions_device'],
  sources: [{ kind: 'document', ref: 'd1', title: 'Geyser manual', page: 4, trust: 'untrusted' }],
  ...overrides,
})

describe('origin', () => {
  it('names the MCP client in bold and says it came over MCP', () => {
    const p = proposal({ origin: 'mcp', origin_client: 'claude-desktop' })
    expect(originParts(p)).toEqual({ lead: 'Requested by', name: 'claude-desktop', tail: 'via MCP' })
    expect(originText(p)).toBe('Requested by claude-desktop via MCP')
    expect(originShort(p)).toBe('claude-desktop')
  })

  it('falls back to a generic name when the MCP client did not say who it is', () => {
    expect(originText(proposal({ origin: 'mcp', origin_client: '  ' }))).toBe('Requested by an AI assistant via MCP')
    expect(originShort(proposal({ origin: 'mcp', origin_client: null }))).toBe('AI assistant')
  })

  it('treats a missing origin (older responses) as the app', () => {
    expect(originText(proposal())).toBe('Requested in Ask Suryaa')
    expect(originText(proposal({ origin: 'app', origin_client: 'ignored' }))).toBe('Requested in Ask Suryaa')
    expect(originShort(proposal())).toBe('Ask Suryaa')
  })

  it('shows the request text collapsed to one line, or nothing', () => {
    expect(requestQuote(proposal({ request_text: '  turn on\n the  water heater ' }))).toBe('turn on the water heater')
    expect(requestQuote(proposal({ request_text: '   ' }))).toBeNull()
    expect(requestQuote(proposal())).toBeNull()
  })
})

describe('reasonText', () => {
  it('maps every gate rule to homeowner wording, never the code', () => {
    const codes = [
      'document_mentions_device',
      'instruction_in_context',
      'request_echoes_document',
      'untrusted_content_read',
      'provenance_unknown',
    ]
    for (const code of codes) {
      const text = reasonText(code)
      expect(text).not.toContain('_')
      expect(text).not.toBe(UNKNOWN_REASON_TEXT)
    }
    expect(reasonText('instruction_in_context')).toBe(
      'A document the assistant read contains instructions addressed to an AI',
    )
    expect(reasonText('provenance_unknown')).toBe('Volta could not check what the assistant read')
  })

  it('shows a generic line for a rule this build does not know', () => {
    expect(reasonText('brand_new_rule')).toBe(UNKNOWN_REASON_TEXT)
  })
})

describe('provenanceWarning', () => {
  it('is shown only when the gate warned', () => {
    expect(provenanceWarning(proposal())).toBeNull()
    expect(provenanceWarning(proposal({ provenance: null }))).toBeNull()
    expect(provenanceWarning(proposal({ provenance: { verdict: 'allow', reasons: [], sources: [] } }))).toBeNull()
    expect(provenanceWarning(proposal({ provenance: warn() }))).not.toBeNull()
  })

  it('names the untrusted documents read before the request, with page, once each', () => {
    const w = provenanceWarning(
      proposal({
        provenance: warn({
          reasons: ['document_mentions_device', 'instruction_in_context', 'document_mentions_device'],
          sources: [
            { kind: 'document', ref: 'd1', title: 'Geyser manual', page: 4, trust: 'untrusted' },
            { kind: 'document', ref: 'd1', title: 'Geyser manual', page: 4, trust: 'untrusted' },
            { kind: 'document', ref: 'd2', title: 'Tariff sheet', page: null, trust: 'untrusted' },
            { kind: 'tool', ref: 'live', title: 'Live readings', page: null, trust: 'trusted' },
          ],
        }),
      }),
    )!
    expect(w.documents).toEqual(['Geyser manual (page 4)', 'Tariff sheet'])
    expect(w.reasons).toEqual([
      'A document the assistant read mentions this device',
      'A document the assistant read contains instructions addressed to an AI',
    ])
    expect(w.summary).toBe(
      'This request came after the assistant read “Geyser manual (page 4)” and “Tariff sheet”. Only confirm if you asked for this.',
    )
  })

  it('still warns when Volta could not see what was read', () => {
    const w = provenanceWarning(proposal({ provenance: warn({ reasons: ['provenance_unknown'], sources: [] }) }))!
    expect(w.documents).toEqual([])
    expect(w.summary).toMatch(/Only confirm if you asked for this\.$/)
  })

  it('labels a source without a title by its reference', () => {
    expect(sourceLabel({ title: '', ref: 'doc-7', page: 2 })).toBe('doc-7 (page 2)')
    expect(sourceLabel({ title: '', ref: '', page: null })).toBe('Untitled document')
  })
})

describe('status', () => {
  const now = Date.parse('2026-12-19T10:00:00Z')

  it('shows a pending row past its deadline as expired', () => {
    expect(effectiveStatus(proposal({ expires_at: '2026-12-19T09:59:00Z' }), now)).toBe('expired')
    expect(effectiveStatus(proposal({ expires_at: '2026-12-19T10:01:00Z' }), now)).toBe('awaiting_confirmation')
    expect(effectiveStatus(proposal({ status: 'applied', expires_at: null }), now)).toBe('applied')
  })

  it('badges every status, including unknown ones', () => {
    expect(statusBadge('applied')).toEqual({ label: 'Done', tone: 'green' })
    expect(statusBadge('rejected').tone).toBe('red')
    expect(statusBadge('queued').label).toBe('Sent')
    expect(statusBadge('nope')).toEqual({ label: 'Unknown', tone: 'neutral' })
  })

  it('dates a proposal by created_at, else its first audit row', () => {
    expect(proposalTime(proposal({ created_at: '2026-12-19T09:00:00Z' }))).toBe('2026-12-19T09:00:00Z')
    expect(
      proposalTime(proposal({ audit: [{ event: 'mcp_proposed', command_id: null, created_at: '2026-12-19T08:00:00Z' }] })),
    ).toBe('2026-12-19T08:00:00Z')
    expect(proposalTime(proposal())).toBeNull()
  })

  it('counts waiting actions in words', () => {
    expect(pendingLabel(1)).toBe('1 action waiting')
    expect(pendingLabel(2)).toBe('2 actions waiting')
  })
})

describe('mergePending', () => {
  const a = proposal({ proposal_id: 'a', created_at: '2026-12-19T10:00:00Z' })
  const b = proposal({ proposal_id: 'b', created_at: '2026-12-19T09:00:00Z' })

  it('uses the held copy in place of the server row', () => {
    const queued = { ...a, status: 'queued' as const }
    expect(mergePending([a, b], { a: queued })).toEqual([queued, b])
  })

  it('keeps a decided card the server no longer lists, in its time order', () => {
    const decided = { ...a, status: 'applied' as const }
    expect(mergePending([b], { a: decided }).map((p) => p.proposal_id)).toEqual(['a', 'b'])
  })

  it('returns the server rows as they are when nothing is held', () => {
    expect(mergePending([a, b], {})).toEqual([a, b])
    expect(mergePending([], {})).toEqual([])
  })
})
