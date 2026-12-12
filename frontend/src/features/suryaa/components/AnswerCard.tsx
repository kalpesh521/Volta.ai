import { useId, useState } from 'react'
import { SuryaaOrb } from '@/components/app/Brand'
import { ThumbDownIcon, ThumbUpIcon } from '@/components/ui/icons'
import { useAppDispatch } from '@/app/hooks'
import { formatTime } from '@/lib/dates'
import { cn } from '@/lib/cn'
import { formatEvidenceValue, toView, type SuryaaResponse } from '../answer'
import { FEEDBACK_REASONS, useAnswerFeedback } from '../feedback'
import { useSuggestedPrompts } from '../hooks'
import { askSuryaa } from '../suryaaSlice'
import { ConfirmationCard } from './ConfirmationCard'

const prose = 'text-[14px] leading-relaxed text-ink whitespace-pre-line'

function Section({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[11px] font-medium text-mute">{label}</span>
      <p className="text-[13px] leading-relaxed whitespace-pre-line text-ink-2">{text}</p>
    </div>
  )
}

function RefusalChips() {
  const dispatch = useAppDispatch()
  const prompts = useSuggestedPrompts(3)
  return (
    <>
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
    </>
  )
}

function Feedback({ response }: { response: SuryaaResponse }) {
  const feedback = useAnswerFeedback(response)
  const thumb = (rating: 'up' | 'down') =>
    cn(
      'grid size-8 place-items-center rounded-full transition-colors disabled:opacity-40',
      feedback.rating === rating
        ? rating === 'up'
          ? 'text-success-ink'
          : 'text-danger-ink'
        : 'text-mute hover:text-ink',
    )
  return (
    <>
      <button
        type="button"
        aria-pressed={feedback.rating === 'up'}
        aria-label="Helpful"
        disabled={!feedback.enabled}
        onClick={() => feedback.rate('up')}
        className={thumb('up')}
      >
        <ThumbUpIcon size={14} />
      </button>
      <button
        type="button"
        aria-pressed={feedback.rating === 'down'}
        aria-label="Not helpful"
        disabled={!feedback.enabled}
        onClick={() => feedback.rate('down')}
        className={thumb('down')}
      >
        <ThumbDownIcon size={14} />
      </button>
      {feedback.rating === 'down' && (
        <div className="flex w-full flex-wrap items-center gap-1.5 pt-1" role="group" aria-label="What went wrong?">
          <span className="text-mute">What went wrong?</span>
          {FEEDBACK_REASONS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-pressed={feedback.reason === value}
              onClick={() => feedback.explain(value)}
              className={cn(
                'min-h-7 rounded-full border px-2.5 text-[11px] transition-colors',
                feedback.reason === value
                  ? 'border-volta/50 text-ink'
                  : 'border-line text-ink-2 hover:text-ink',
              )}
            >
              {label}
            </button>
          ))}
          {feedback.reason && <span className="text-mute">Thanks, noted.</span>}
        </div>
      )}
      {feedback.error && (
        <p role="alert" className="w-full text-danger-ink">
          {feedback.error}
        </p>
      )}
    </>
  )
}

export function AnswerCard({ response }: { response: SuryaaResponse }) {
  const [showWork, setShowWork] = useState(false)
  const workId = useId()
  const view = toView(response)
  const { answer } = response
  const stale = !view.conversational && response.data_freshness && response.data_freshness.status !== 'fresh'
  const dataTime = answer.data_time && answer.data_time !== 'unavailable' ? formatTime(answer.data_time) : null

  return (
    <article className="@container app-card flex animate-[card-in_500ms_var(--ease-out-expo)_both] flex-col gap-3 p-4 @md:p-5">
      <header className="flex items-center gap-2.5">
        <SuryaaOrb size={22} />
        <span className="text-[12px] font-semibold text-ink">Suryaa</span>
        {response.restored && <span className="text-[11px] text-mute">· From earlier</span>}
      </header>
      {stale && (
        <p className="rounded-[10px] border border-solar/30 bg-solar/10 px-3 py-2 text-[12px] text-accent-ink">
          Data is {response.data_freshness?.status === 'missing' ? 'missing' : 'not fresh'}, so this answer
          may be less precise.
        </p>
      )}
      <p className={prose}>
        {view.summary ||
          (view.refusal
            ? 'I can help with your home’s energy, solar, bills and appliances. That one’s outside what I can do.'
            : '')}
      </p>
      {view.refusal && <RefusalChips />}
      {view.details.map((text) => (
        <p key={text} className="text-[13px] leading-relaxed whitespace-pre-line text-ink-2">
          {text}
        </p>
      ))}
      {view.why && <Section label="Why" text={view.why} />}
      {view.todo && <Section label="What to do" text={view.todo} />}
      {view.impact && (
        <p className="self-start rounded-full border border-volta/25 bg-volta/[0.07] px-3 py-1 font-mono text-[11px] text-accent-ink">
          {view.impact}
        </p>
      )}
      {view.format === 'document' && (response.sources ?? []).length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Sources">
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
      {response.proposal && <ConfirmationCard proposal={response.proposal} householdId={response.household_id} />}
      <footer className="flex flex-wrap items-center gap-x-2 gap-y-1 pt-1 text-[11px]">
        {!view.conversational && dataTime && <span className="font-mono text-mute">Data: {dataTime}</span>}
        {view.confidenceNote && <span className="text-mute">· {view.confidenceNote}</span>}
        <span className="flex-1" />
        {view.evidence.length > 0 && (
          <button
            type="button"
            aria-expanded={showWork}
            aria-controls={workId}
            onClick={() => setShowWork((v) => !v)}
            className="min-h-8 rounded-[9px] px-2 text-ink-2 underline-offset-2 hover:text-ink hover:underline"
          >
            How I worked this out
          </button>
        )}
        <Feedback response={response} />
      </footer>
      {showWork && view.evidence.length > 0 && (
        <div id={workId} className="rounded-[12px] border border-line bg-field/60 p-3 text-[12px]">
          <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1.5">
            {view.evidence.map((item) => (
              <div key={item.label} className="contents">
                <dt className="text-ink-2">{item.label}</dt>
                <dd className="text-right font-mono text-ink">{formatEvidenceValue(item)}</dd>
              </div>
            ))}
          </dl>
          {dataTime && <p className="mt-2 text-mute">Readings as of {dataTime}</p>}
        </div>
      )}
    </article>
  )
}
