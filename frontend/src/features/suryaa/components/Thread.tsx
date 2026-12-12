import { useEffect, useRef } from 'react'
import { useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { selectTurns } from '../suryaaSlice'
import { AnswerCard } from './AnswerCard'

const FIRST_STAGE = 'Reading your live data…'

function TypingDots() {
  return (
    <span className="flex gap-1" aria-hidden>
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="size-1.5 rounded-full bg-solar"
          style={{ animation: `typing 1.2s ${i * 0.15}s infinite` }}
        />
      ))}
    </span>
  )
}

export function Thread() {
  const turns = useAppSelector(selectTurns)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [turns])

  return (
    <div className="flex flex-col gap-4" aria-live="polite">
      {turns.map((turn) =>
        turn.role === 'user' ? (
          <p
            key={turn.id}
            className="ml-auto max-w-[85%] animate-[fadeIn_300ms_ease-out] rounded-[13px] rounded-br-[4px] border border-volta/25 bg-volta/12 px-4 py-2.5 text-[13px] text-ink"
          >
            {turn.text}
          </p>
        ) : turn.status === 'thinking' ? (
          <div key={turn.id} className="flex items-center gap-3 text-[12px] text-ink-2" role="status">
            <SuryaaOrb size={28} thinking />
            <span className="flex flex-col gap-1.5">
              <TypingDots />
              <span key={turn.stages.length} className="animate-[fadeIn_300ms_ease-out]">
                {turn.stages.at(-1) ?? FIRST_STAGE}
              </span>
            </span>
          </div>
        ) : turn.status === 'error' ? (
          <p
            key={turn.id}
            role="alert"
            className="rounded-[12px] border border-danger/40 bg-danger/10 px-4 py-3 text-[13px] text-danger-ink"
          >
            {turn.error}
          </p>
        ) : (
          turn.response && (
            <ErrorBoundary
              key={turn.id}
              fallback={
                <p
                  role="alert"
                  className="rounded-[12px] border border-line bg-field/60 px-4 py-3 text-[13px] text-ink-2"
                >
                  Suryaa answered, but this answer couldn’t be displayed. Please ask again.
                </p>
              }
            >
              <AnswerCard response={turn.response} />
            </ErrorBoundary>
          )
        ),
      )}
      <div ref={end} />
    </div>
  )
}
