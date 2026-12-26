import type { AnswerBody, SupervisorResponse } from '@/api/endpoints/assistant'
import { plainDashes } from '@/lib/plainText'

/**
 * The answer contract as the server sends it now. `api/endpoints/assistant.ts` still has the older shape, so the extra
 * fields are declared here as optional and read through `toView`: an answer stored before they existed still renders.
 */
export type AnswerFormat = 'chat' | 'fact' | 'advice' | 'plan' | 'action' | 'document'
export type EvidenceItem = { label: string; value: number | string; unit: string | null }
export type FeedbackRating = 'up' | 'down'

export type SuryaaAnswer = AnswerBody & { format?: AnswerFormat | null; summary?: string | null }
export type SuryaaResponse = Omit<SupervisorResponse, 'answer' | 'route'> & {
  answer: SuryaaAnswer
  route: SupervisorResponse['route'] | 'direct'
  evidence?: EvidenceItem[] | null
  meta?: { request_id?: string | null } | null
  /** Set on answers restored from stored history. */
  restored?: boolean
  /** The rating this answer already has (restored history). */
  feedback?: FeedbackRating | null
}

const FORMATS: AnswerFormat[] = ['chat', 'fact', 'advice', 'plan', 'action', 'document']

/** Wording that says nothing: never shown as an impact chip. */
const BOILERPLATE =
  /^(?:informational only|none|not enough data to estimate|no significant impact expected|n\/a)\b/i

/** Trimmed, with em/en dashes from generated text rewritten as a person would write them. */
const clean = (text: string | null | undefined) => plainDashes((text ?? '').trim())
const same = (a: string, b: string) =>
  a.replace(/\W+/g, ' ').trim().toLowerCase() === b.replace(/\W+/g, ' ').trim().toLowerCase()

export type AnswerView = {
  format: AnswerFormat
  /** The direct answer, shown first as plain prose. */
  summary: string
  /** fact / document / legacy: extra detail under the summary, muted. */
  details: string[]
  why: string
  todo: string
  impact: string
  refusal: boolean
  /** No confidence wording, no data time: a greeting or a refusal. */
  conversational: boolean
  confidenceNote: string | null
  evidence: EvidenceItem[]
  requestId: string | null
}

const confidenceNote = (confidence: SupervisorResponse['confidence']) =>
  confidence === 'low' ? 'Low confidence, check before acting' : confidence === 'medium' ? 'Estimate' : null

export function toView(response: SuryaaResponse): AnswerView {
  const answer = response.answer
  const refusal = response.route === 'refusal'
  const legacy = !clean(answer.summary)
  const format: AnswerFormat =
    answer.format && FORMATS.includes(answer.format)
      ? answer.format
      : response.route === 'direct'
        ? 'chat'
        : response.proposal
          ? 'action'
          : 'advice'
  const observation = clean(answer.observation)
  const explanation = clean(answer.explanation)
  const recommendation = clean(answer.recommendation)
  const impactText = clean(answer.estimated_impact)
  const summary = legacy ? observation : clean(answer.summary)
  const conversational = refusal || response.route === 'direct' || format === 'chat'
  const notSummary = (text: string) => text && !same(text, summary)

  let details: string[] = []
  let why = ''
  let todo = ''
  if (format === 'advice' || format === 'plan') {
    // A legacy answer's observation is the summary; its explanation is the "why".
    why = notSummary(explanation) ? explanation : ''
    todo = notSummary(recommendation) ? recommendation : ''
    if (!legacy && notSummary(observation) && !same(observation, explanation)) details = [observation]
  } else if (format === 'fact' || format === 'document' || format === 'action') {
    details = [observation, explanation].filter((t, i, all) => notSummary(t) && all.indexOf(t) === i)
    if (format !== 'action') todo = notSummary(recommendation) ? recommendation : ''
  }
  const impact =
    (format === 'advice' || format === 'plan') && impactText && !BOILERPLATE.test(impactText)
      ? impactText
      : ''

  return {
    format,
    summary: summary || recommendation || explanation,
    details: conversational ? [] : details,
    why: conversational ? '' : why,
    todo: conversational ? '' : todo,
    impact: conversational ? '' : impact,
    refusal,
    conversational,
    confidenceNote: conversational ? null : confidenceNote(response.confidence),
    evidence: conversational ? [] : (response.evidence ?? []).filter((e) => e && e.label),
    requestId: response.meta?.request_id ?? null,
  }
}

export const formatEvidenceValue = ({ value, unit }: EvidenceItem) => {
  const text = typeof value === 'number' ? value.toLocaleString('en-IN', { maximumFractionDigits: 2 }) : value
  if (!unit) return text
  if (unit === '₹') return `₹${text}`
  return unit === '%' ? `${text}%` : `${text} ${unit}`
}
