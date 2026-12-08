import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { formatEvidenceValue, toView, type SuryaaResponse } from './answer'
import { AnswerCard } from './components/AnswerCard'

vi.mock('@/app/hooks', () => ({ useAppDispatch: () => vi.fn() }))
vi.mock('./hooks', () => ({ useSuggestedPrompts: () => ['How much solar today?'] }))
vi.mock('./components/ConfirmationCard', () => ({ ConfirmationCard: () => null }))

const base = (overrides: Partial<SuryaaResponse> = {}, answer: Partial<SuryaaResponse['answer']> = {}): SuryaaResponse => ({
  household_id: 'h1',
  question: 'q',
  conversation_id: 'c1',
  answer: {
    observation: '',
    explanation: '',
    recommendation: '',
    estimated_impact: '',
    data_time: '2026-12-04T03:11:00Z',
    ...answer,
  },
  confidence: 'high',
  warnings: [],
  tools_used: ['live_energy_state', 'device_readings'],
  data_freshness: { status: 'fresh', data_time: '2026-12-04T03:11:00Z', age_seconds: 4 },
  sources: [],
  route: 'single',
  proposal: null,
  meta: { request_id: 'r1' },
  ...overrides,
})

const render = (response: SuryaaResponse) => renderToStaticMarkup(createElement(AnswerCard, { response }))

describe('toView', () => {
  it('a chat answer is its summary only, with no confidence or evidence', () => {
    const view = toView(
      base({ route: 'direct', evidence: [{ label: 'Solar now', value: 2.1, unit: 'kW' }] }, {
        format: 'chat',
        summary: 'Hi! What would you like to know?',
      }),
    )
    expect(view).toMatchObject({ summary: 'Hi! What would you like to know?', details: [], why: '', todo: '', impact: '' })
    expect(view.conversational).toBe(true)
    expect(view.confidenceNote).toBeNull()
    expect(view.evidence).toEqual([])
  })

  it('advice splits why, what to do and a real impact', () => {
    const view = toView(
      base({ confidence: 'medium' }, {
        format: 'advice',
        summary: 'Wait until about 11:00.',
        observation: 'Surplus is 0.53 kW.',
        explanation: 'The washing machine needs 2 kW.',
        recommendation: 'Start it at 11:00.',
        estimated_impact: 'About 1.47 kW from the grid if run now.',
      }),
    )
    expect(view.why).toBe('The washing machine needs 2 kW.')
    expect(view.todo).toBe('Start it at 11:00.')
    expect(view.impact).toBe('About 1.47 kW from the grid if run now.')
    expect(view.confidenceNote).toBe('Estimate')
  })

  it('drops boilerplate impact and repeats of the summary', () => {
    const view = toView(
      base({}, {
        format: 'plan',
        summary: 'Run the geyser first.',
        explanation: 'Run the geyser first.',
        estimated_impact: 'Not enough data to estimate.',
      }),
    )
    expect(view.why).toBe('')
    expect(view.impact).toBe('')
  })

  it('a legacy four-field answer uses its observation as the summary', () => {
    const view = toView(
      base({}, { observation: 'Battery at 80%.', explanation: 'Solar charged it.', recommendation: 'Nothing to do.' }),
    )
    expect(view.format).toBe('advice')
    expect(view.summary).toBe('Battery at 80%.')
    expect(view.why).toBe('Solar charged it.')
    expect(view.todo).toBe('Nothing to do.')
  })

  it('fact keeps extra detail that is not the summary', () => {
    const view = toView(base({}, { format: 'fact', summary: 'Solar is 2.1 kW.', observation: 'Solar is 2.1 kW.', explanation: 'Clear sky.' }))
    expect(view.details).toEqual(['Clear sky.'])
  })

  it('low confidence is worded plainly; high says nothing', () => {
    expect(toView(base({ confidence: 'low' }, { format: 'fact', summary: 's' })).confidenceNote).toMatch(/check before acting/)
    expect(toView(base({ confidence: 'high' }, { format: 'fact', summary: 's' })).confidenceNote).toBeNull()
  })
})

describe('formatEvidenceValue', () => {
  it('places units the Indian way', () => {
    expect(formatEvidenceValue({ label: 'a', value: 2.134, unit: 'kW' })).toBe('2.13 kW')
    expect(formatEvidenceValue({ label: 'a', value: 1250, unit: '₹' })).toBe('₹1,250')
    expect(formatEvidenceValue({ label: 'a', value: 80, unit: '%' })).toBe('80%')
    expect(formatEvidenceValue({ label: 'a', value: '11:00-12:00', unit: null })).toBe('11:00-12:00')
  })
})

describe('AnswerCard', () => {
  it('renders a chat answer as prose with no section labels, data time or confidence', () => {
    const html = render(base({ route: 'direct' }, { format: 'chat', summary: 'Hello! Ask me anything about your energy.' }))
    expect(html).toContain('Hello! Ask me anything about your energy.')
    for (const label of ['Observation', 'Why', 'What to do', 'Data:', 'confidence', 'How I worked this out']) {
      expect(html).not.toContain(label)
    }
  })

  it('renders advice with Why, What to do and an impact chip, never "high confidence"', () => {
    const html = render(
      base({}, {
        format: 'advice',
        summary: 'Wait for more sun.',
        explanation: 'It needs 2 kW.',
        recommendation: 'Start at 11:00.',
        estimated_impact: 'Saves about ₹12.',
      }),
    )
    expect(html).toContain('Why')
    expect(html).toContain('What to do')
    expect(html).toContain('Saves about ₹12.')
    expect(html).not.toMatch(/high confidence/i)
    expect(html).not.toMatch(/Observation|Estimated impact/i)
  })

  it('renders a legacy stored answer and labels it as earlier', () => {
    const html = render(base({ restored: true }, { observation: 'Battery at 80%.', explanation: 'Solar charged it.' }))
    expect(html).toContain('Battery at 80%.')
    expect(html).toContain('Solar charged it.')
    expect(html).toContain('From earlier')
  })

  it('offers "How I worked this out" only when there is evidence, and never shows tool names', () => {
    const without = render(base({}, { format: 'fact', summary: 'Solar is 2.1 kW.' }))
    expect(without).not.toContain('How I worked this out')
    const withEvidence = render(
      base({ evidence: [{ label: 'Solar now', value: 2.1, unit: 'kW' }] }, { format: 'fact', summary: 'Solar is 2.1 kW.' }),
    )
    expect(withEvidence).toContain('How I worked this out')
    expect(withEvidence).not.toMatch(/live_energy_state|live energy state|live telemetry/)
  })

  it('disables the thumbs when the answer has no request id', () => {
    const html = render(base({ meta: null }, { format: 'fact', summary: 's' }))
    expect(html).toMatch(/aria-label="Helpful"[^>]*disabled|disabled[^>]*aria-label="Helpful"/)
  })
})
