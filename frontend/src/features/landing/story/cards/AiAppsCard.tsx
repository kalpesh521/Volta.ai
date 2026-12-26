import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { BoltIcon, CheckIcon, LockIcon, SparkleIcon } from '@/components/ui/icons'
import { storyCardsContent } from '@/content/landing'
import { cn } from '@/lib/cn'
import type { StoryCardProps } from './index'

type Decision = 'pending' | 'confirmed' | 'declined'

/** The chat plays out one beat at a time: question, Volta lookup, answer, then the request that waits for you. */
const BEATS_MS = [250, 850, 2100, 3000] as const
const LAST_BEAT = BEATS_MS.length

function useChatBeat(active: boolean) {
  const reduced = useReducedMotion() ?? false
  const [beat, setBeat] = useState(0)
  useEffect(() => {
    if (reduced) return
    const timers = active
      ? BEATS_MS.map((ms, i) => window.setTimeout(() => setBeat(i + 1), ms))
      : // Rewind only once the card has faded out, so it replays next time.
        [window.setTimeout(() => setBeat(0), 700)]
    return () => timers.forEach((id) => window.clearTimeout(id))
  }, [active, reduced])
  return reduced ? LAST_BEAT : beat
}

const appear = (shown: boolean) =>
  cn(
    'transition-all duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]',
    shown ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-2 opacity-0',
  )

export function AiAppsCard({ active = false }: StoryCardProps) {
  const [decision, setDecision] = useState<Decision>('pending')
  const beat = useChatBeat(active)
  const t = storyCardsContent.aiApps

  return (
    <div className="space-y-3">
      {/* The user's own AI app, talking to Volta over MCP. */}
      <div className="relative rounded-[20px] bg-gradient-to-br from-solar/60 via-line to-volta/60 p-px shadow-[0_0_40px_-12px_rgba(255,106,19,0.55)]">
        <div className="relative overflow-hidden rounded-[19px] bg-surface/95 p-4 backdrop-blur-xl">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 opacity-[0.07] [background-image:linear-gradient(var(--t-text)_1px,transparent_1px),linear-gradient(90deg,var(--t-text)_1px,transparent_1px)] [background-size:18px_18px]"
          />
          <div className="relative flex items-center gap-2">
            <span className="flex gap-1" aria-hidden>
              <span className="size-2 rounded-full bg-volta/80" />
              <span className="size-2 rounded-full bg-solar/80" />
              <span className="size-2 rounded-full bg-success/80" />
            </span>
            <p className="min-w-0 flex-1 truncate text-[12px] font-medium text-ink">{t.appName}</p>
            <span className="flex items-center gap-1.5 rounded-full border border-success/40 px-2 py-0.5 font-mono text-[10px] text-success-ink">
              <span className="relative flex size-1.5">
                <span className="absolute inset-0 animate-ping rounded-full bg-success" />
                <span className="relative size-1.5 rounded-full bg-success" />
              </span>
              MCP
            </span>
          </div>
          <p className="relative mt-0.5 pl-[42px] font-mono text-[10px] text-mute">{t.linked}</p>

          <div className="relative mt-3 space-y-2.5" aria-live="polite">
            <div
              className={cn(
                'ml-auto w-fit max-w-[85%] rounded-[14px] rounded-br-[4px] bg-sunrise px-3.5 py-2 text-[13px] font-medium text-obsidian',
                appear(beat >= 1),
              )}
            >
              {t.question}
            </div>

            <div className={cn('flex items-center gap-2 font-mono text-[11px]', appear(beat >= 2))}>
              <span
                className={cn(
                  'grid size-5 shrink-0 place-items-center rounded-md',
                  beat >= 3 ? 'bg-success text-obsidian' : 'bg-volta/15 text-volta-ink',
                )}
              >
                {beat >= 3 ? <CheckIcon size={11} strokeWidth={2.6} /> : <BoltIcon size={11} />}
              </span>
              <span
                className={cn('rounded px-1.5 py-0.5', beat >= 3 ? 'text-ink-2' : 'shimmer text-volta-ink')}
              >
                {beat >= 3 ? t.toolDone : t.thinking}
              </span>
            </div>

            <div
              className={cn(
                'w-fit max-w-[92%] rounded-[14px] rounded-bl-[4px] border border-line bg-surface-2 px-3.5 py-2.5',
                appear(beat >= 3),
              )}
            >
              <p className="flex items-center gap-1.5 text-[10px] text-mute">
                <SparkleIcon size={11} className="text-accent-ink" /> {t.appName}
              </p>
              <p className="mt-1 text-[13px] leading-snug text-ink">{t.answer}</p>
              <dl className="mt-2 flex gap-1.5">
                {t.answerStats.map((s) => (
                  <div key={s.label} className="rounded-lg border border-line bg-surface px-2 py-1">
                    <dt className="text-[9px] tracking-[0.06em] text-mute uppercase">{s.label}</dt>
                    <dd className="font-mono text-[12px] text-accent-ink tabular">{s.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </div>

          <ul className="relative mt-3 flex flex-wrap gap-1.5 max-lg:hidden">
            {t.scopes.map(({ key, label }) => {
              const gated = key === 'actions'
              return (
                <li
                  key={key}
                  className={cn(
                    'flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px]',
                    gated ? 'border-volta/40 text-volta-ink' : 'border-success/35 text-ink-2',
                  )}
                >
                  {gated ? <LockIcon size={10} /> : <CheckIcon size={10} className="text-success-ink" />}
                  {label}
                </li>
              )
            })}
          </ul>
        </div>
      </div>

      {/* The one thing an AI app cannot do on its own: switch something in your home. */}
      <div
        className={cn(
          'relative overflow-hidden rounded-[18px] border border-volta/50 bg-surface/95 p-4 backdrop-blur-xl',
          decision === 'pending' &&
            'shadow-[0_0_0_4px_rgba(255,106,19,0.10),0_0_32px_-10px_rgba(255,106,19,0.7)]',
          appear(beat >= 4),
        )}
        aria-live="polite"
      >
        <span aria-hidden className="absolute inset-y-0 left-0 w-1 bg-sunrise" />
        <p className="flex items-center gap-1.5 font-mono text-[10px] tracking-[0.06em] text-volta-ink uppercase">
          <LockIcon size={11} /> {t.pendingLabel}
        </p>
        <div className="mt-1.5 flex items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[15px] font-medium text-ink">{t.pendingText}</p>
            <p className="text-[11px] text-ink-2">{t.pendingFrom}</p>
          </div>
          {decision === 'pending' && (
            <div className="flex shrink-0 gap-2">
              <button
                type="button"
                onClick={() => setDecision('declined')}
                className="rounded-full border border-line-strong px-3 py-1.5 text-[12px] text-ink-2 hover:text-ink"
              >
                {t.decline}
              </button>
              <button
                type="button"
                onClick={() => setDecision('confirmed')}
                className="rounded-full bg-sunrise px-3.5 py-1.5 text-[12px] font-medium text-obsidian shadow-[0_0_18px_-4px_rgba(255,106,19,0.8)]"
              >
                {t.confirm}
              </button>
            </div>
          )}
        </div>
        {decision !== 'pending' && (
          <p
            className={cn(
              'mt-2.5 flex items-center gap-1.5 font-mono text-[11px]',
              decision === 'confirmed' ? 'text-success-ink' : 'text-mute',
            )}
          >
            {decision === 'confirmed' && <CheckIcon size={12} />}
            {decision === 'confirmed' ? t.confirmed : t.declined}
          </p>
        )}
        <p className="mt-2.5 text-[10px] text-mute max-lg:hidden">{t.footnote}</p>
      </div>
    </div>
  )
}
