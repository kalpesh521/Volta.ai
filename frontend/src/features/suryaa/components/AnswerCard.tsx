import { useState } from 'react'
import type { SupervisorResponse } from '@/api/endpoints/assistant'
import { Badge } from '@/components/app/Badge'
import { SuryaaOrb } from '@/components/app/Brand'
import {
  ArrowRightIcon,
  BulbIcon,
  EyeIcon,
  RupeeIcon,
  ThumbDownIcon,
  ThumbUpIcon,
} from '@/components/ui/icons'
import { formatTime } from '@/lib/dates'
import { cn } from '@/lib/cn'
import { ConfirmationCard } from './ConfirmationCard'
import { useAppDispatch } from '@/app/hooks'
import { useSuggestedPrompts } from '../hooks'
import { askSuryaa } from '../suryaaSlice'

const SECTIONS = [
  { key: 'observation', label: 'Observation', icon: EyeIcon },
  { key: 'explanation', label: 'Explanation', icon: BulbIcon },
  { key: 'recommendation', label: 'Recommendation', icon: ArrowRightIcon },
  { key: 'estimated_impact', label: 'Estimated impact', icon: RupeeIcon },
] as const

const CONFIDENCE_TONE = { high: 'green', medium: 'yellow', low: 'orange' } as const

export function AnswerCard({ response }: { response: SupervisorResponse }) {
  const dispatch = useAppDispatch()
  const [showNumbers, setShowNumbers] = useState(false)
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(null)
  const prompts = useSuggestedPrompts(3)
  const { answer } = response
  const refusal = response.route === 'refusal'
  const stale = !refusal && response.data_freshness && response.data_freshness.status !== 'fresh'

  return (
    <article className="@container app-card flex animate-[card-in_500ms_var(--ease-out-expo)_both] flex-col gap-4 p-4 @md:p-5">
      <header className="flex items-center gap-2.5">
        <SuryaaOrb size={22} />
        <span className="text-[12px] font-semibold text-ink">Suryaa</span>
      </header>
      {stale && (
        <p className="rounded-[10px] border border-solar/30 bg-solar/10 px-3 py-2 text-[12px] text-accent-ink">
          Data is {response.data_freshness?.status === 'missing' ? 'missing' : 'not fresh'}, so this answer
          may be less precise.
        </p>
      )}
      {refusal ? (
        <div className="flex flex-col gap-3">
          <p className="text-[14px] text-ink">
            {answer.observation ||
              'I can help with your home’s energy, solar, bills and appliances. That one’s outside what I can do.'}
          </p>
          <p className="text-[12px] text-ink-2">I’m best at questions about your energy. Try one of these:</p>
          <ul className="flex flex-wrap gap-2">
            {prompts.map((prompt) => (
              <li key={prompt}>
                <button
                  type="button"
                  onClick={() => void dispatch(askSuryaa(prompt))}
                  className="min-h-9 rounded-full border border-line px-3 text-[12px] text-ink-2 transition-colors hover:border-volta/40 hover:text-ink"
                >
                  {prompt}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <dl className="grid gap-4 @lg:grid-cols-2">
          {SECTIONS.map(({ key, label, icon: Icon }) =>
            answer[key] ? (
              <div key={key} className="flex gap-3">
                <span className="grid size-8 shrink-0 place-items-center rounded-full border border-line text-accent-ink">
                  <Icon size={15} />
                </span>
                <div className="min-w-0">
                  <dt className="text-[10px] tracking-[0.08em] text-mute uppercase">{label}</dt>
                  <dd
                    className={cn(
                      'mt-1 text-[13px] leading-relaxed text-ink',
                      key === 'estimated_impact' && 'font-mono text-accent-ink',
                    )}
                  >
                    {answer[key]}
                  </dd>
                </div>
              </div>
            ) : null,
          )}
        </dl>
      )}
      {(response.sources ?? []).length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {(response.sources ?? []).map((source) => (
            <li
              key={`${source.document_id}-${source.page}`}
              className="rounded-full border border-line px-2.5 py-1 font-mono text-[10px] text-ink-2"
            >
              {source.title}
              {source.page ? ` · p.${source.page}` : ''}
            </li>
          ))}
        </ul>
      )}
      {response.proposal && <ConfirmationCard proposal={response.proposal} />}
      <footer className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-[11px]">
        {!refusal && (
          <>
            <span className="font-mono text-mute">
              Data: {answer.data_time ? formatTime(answer.data_time) : 'live'}
            </span>
            <Badge tone={CONFIDENCE_TONE[response.confidence]}>{response.confidence} confidence</Badge>
          </>
        )}
        <span className="flex-1" />
        <button
          type="button"
          aria-pressed={feedback === 'up'}
          aria-label="Helpful"
          onClick={() => setFeedback('up')}
          className={cn(
            'grid size-9 place-items-center rounded-full',
            feedback === 'up' ? 'text-success' : 'text-mute hover:text-ink',
          )}
        >
          <ThumbUpIcon size={15} />
        </button>
        <button
          type="button"
          aria-pressed={feedback === 'down'}
          aria-label="Not helpful"
          onClick={() => setFeedback('down')}
          className={cn(
            'grid size-9 place-items-center rounded-full',
            feedback === 'down' ? 'text-danger' : 'text-mute hover:text-ink',
          )}
        >
          <ThumbDownIcon size={15} />
        </button>
        {!refusal && (
          <button
            type="button"
            aria-expanded={showNumbers}
            onClick={() => setShowNumbers((v) => !v)}
            className="min-h-9 rounded-[9px] border border-line px-3 text-ink-2 hover:text-ink"
          >
            Show the numbers
          </button>
        )}
      </footer>
      {showNumbers && (
        <div className="rounded-[12px] border border-line bg-field/60 p-4 text-[12px]">
          <p className="mb-2 font-semibold text-ink">What Suryaa checked</p>
          <ul className="flex flex-wrap gap-2">
            {(response.tools_used?.length ? response.tools_used : ['live telemetry']).map((tool) => (
              <li
                key={tool}
                className="rounded-full bg-surface-2 px-2.5 py-1 font-mono text-[10px] text-ink-2"
              >
                {tool.replaceAll('_', ' ')}
              </li>
            ))}
          </ul>
          {response.data_freshness?.age_seconds != null && (
            <p className="mt-3 text-mute">Data age: {Math.round(response.data_freshness.age_seconds)} s</p>
          )}
        </div>
      )}
    </article>
  )
}
