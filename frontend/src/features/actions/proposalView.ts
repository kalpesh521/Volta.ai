/**
 * Pure view helpers for device-action proposals from any source: where a proposal came from, the provenance gate's
 * warning (MCP only, see docs/multi-agent/23-mcp-server.md §3) and the status shown in the history list.
 */
import type { ActionProposal, ActionStatus, ProvenanceSource } from '@/api/endpoints/assistant'
import type { BadgeTone } from '@/components/app/Badge'
import { asUtc } from '@/lib/dates'
import { remainingMs } from './confirmation'

/** "Requested by **claude-desktop** via MCP": `name` is the part shown in bold, absent for chat proposals. */
export type OriginParts = { lead: string; name?: string; tail?: string }

export function originParts(proposal: Pick<ActionProposal, 'origin' | 'origin_client'>): OriginParts {
  if (proposal.origin === 'mcp') {
    const name = proposal.origin_client?.trim()
    return { lead: 'Requested by', name: name || 'an AI assistant', tail: 'via MCP' }
  }
  return { lead: 'Requested in Ask Suryaa' }
}

export function originText(proposal: Pick<ActionProposal, 'origin' | 'origin_client'>): string {
  const { lead, name, tail } = originParts(proposal)
  return [lead, name, tail].filter(Boolean).join(' ')
}

/** Short label for the history list: "Ask Suryaa" or the MCP client's name. */
export function originShort(proposal: Pick<ActionProposal, 'origin' | 'origin_client'>): string {
  if (proposal.origin !== 'mcp') return 'Ask Suryaa'
  return proposal.origin_client?.trim() || 'AI assistant'
}

/** The request as the requester wrote it, trimmed; null when there is nothing worth showing. */
export function requestQuote(proposal: Pick<ActionProposal, 'request_text'>): string | null {
  const text = proposal.request_text?.replace(/\s+/g, ' ').trim()
  return text ? text : null
}

/** Homeowner wording for the gate's rule names (backend app/mcp_server gate). Codes are never shown. */
const REASON_TEXT: Record<string, string> = {
  document_mentions_device: 'A document the assistant read mentions this device',
  instruction_in_context: 'A document the assistant read contains instructions addressed to an AI',
  request_echoes_document: 'The request repeats text from a document',
  untrusted_content_read: 'The assistant read documents before asking',
  provenance_unknown: 'Volta could not check what the assistant read',
}

export const UNKNOWN_REASON_TEXT = 'Something the assistant read needs a second look'

export function reasonText(code: string): string {
  return REASON_TEXT[code] ?? UNKNOWN_REASON_TEXT
}

export function sourceLabel(source: Pick<ProvenanceSource, 'title' | 'ref' | 'page'>): string {
  const title = source.title?.trim() || source.ref?.trim() || 'Untitled document'
  return source.page != null ? `${title} (page ${source.page})` : title
}

export type ProvenanceWarning = {
  /** The untrusted documents read before the request, de-duplicated, e.g. "Geyser manual (page 4)". */
  documents: string[]
  /** One human sentence per gate rule that fired, de-duplicated. */
  reasons: string[]
  /** The lead sentence of the warning block. */
  summary: string
}

/** The warning to show before Confirm, or null when the gate did not warn (or the proposal is not from MCP). */
export function provenanceWarning(proposal: Pick<ActionProposal, 'provenance'>): ProvenanceWarning | null {
  const provenance = proposal.provenance
  if (!provenance || provenance.verdict !== 'warn') return null
  const documents = [
    ...new Set((provenance.sources ?? []).filter((s) => s.trust === 'untrusted').map(sourceLabel)),
  ]
  const reasons = [...new Set((provenance.reasons ?? []).map(reasonText))]
  const summary = documents.length
    ? `This request came after the assistant read ${joinTitles(documents)}. Only confirm if you asked for this.`
    : 'Volta could not rule out that this request came from a document the assistant read. Only confirm if you asked for this.'
  return { documents, reasons, summary }
}

function joinTitles(titles: string[]): string {
  const quoted = titles.map((t) => `“${t}”`)
  if (quoted.length <= 2) return quoted.join(' and ')
  return `${quoted.slice(0, -1).join(', ')} and ${quoted.at(-1)}`
}

/** An `awaiting_confirmation` row whose deadline has passed is shown as expired, whatever the stored status says. */
export function effectiveStatus(
  proposal: Pick<ActionProposal, 'status' | 'expires_at'>,
  now: number = Date.now(),
): ActionStatus {
  if (proposal.status === 'awaiting_confirmation' && remainingMs(proposal.expires_at, now) === 0) return 'expired'
  return proposal.status
}

const STATUS_BADGE: Record<ActionStatus, { label: string; tone: BadgeTone }> = {
  awaiting_confirmation: { label: 'Waiting', tone: 'orange' },
  queued: { label: 'Sent', tone: 'yellow' },
  applied: { label: 'Done', tone: 'green' },
  failed: { label: 'Failed', tone: 'red' },
  rejected: { label: 'Blocked', tone: 'red' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  expired: { label: 'Expired', tone: 'neutral' },
}

export function statusBadge(status: string): { label: string; tone: BadgeTone } {
  return STATUS_BADGE[status as ActionStatus] ?? { label: 'Unknown', tone: 'neutral' }
}

/** When the proposal was made: `created_at`, else the first audit row (older responses). */
export function proposalTime(proposal: Pick<ActionProposal, 'created_at' | 'audit'>): string | null {
  const raw = proposal.created_at ?? proposal.audit?.[0]?.created_at ?? null
  return raw ? asUtc(raw) : null
}

/** "1 action waiting" / "2 actions waiting". */
export function pendingLabel(count: number): string {
  return `${count} ${count === 1 ? 'action' : 'actions'} waiting`
}

/**
 * The "Waiting for you" list: the server's pending rows, with any copy the page already holds (a decision's answer,
 * a device outcome, a local expiry) taking their place. Held rows the server no longer lists stay, so a card does not
 * vanish under the user's pointer the moment it is confirmed. Newest first.
 */
export function mergePending(server: readonly ActionProposal[], held: Readonly<Record<string, ActionProposal>>) {
  const ids = new Set(server.map((p) => p.proposal_id))
  const merged = [
    ...server.map((p) => held[p.proposal_id] ?? p),
    ...Object.values(held).filter((p) => !ids.has(p.proposal_id)),
  ]
  const time = (p: ActionProposal) => Date.parse(proposalTime(p) ?? '') || 0
  // Array.prototype.sort is stable, so rows without a time keep the server's order.
  return merged.sort((a, b) => time(b) - time(a))
}
