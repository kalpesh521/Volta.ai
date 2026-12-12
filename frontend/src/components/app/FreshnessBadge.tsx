import { useLiveFreshness } from '@/features/energy/useLiveFreshness'
import { cn } from '@/lib/cn'

const TONE = {
  live: 'text-success-ink',
  stale: 'text-accent-ink',
  offline: 'text-danger-ink',
  waiting: 'text-mute',
} as const

/**
 * "● Live" while readings are fresh, "Data 2 min old" (amber) when late, "Offline · last data 09:14" (red). The age is
 * the reading's own timestamp (shared `useLiveFreshness`), never the time the socket last spoke.
 * The text only re-renders when the wording changes (no per-second tick); the exact age is in the tooltip and the
 * screen-reader text, refreshed on hover/focus. Deliberately not an aria-live region.
 */
export function FreshnessBadge({ className }: { className?: string }) {
  const info = useLiveFreshness()
  const refresh = info.refresh

  return (
    <span
      tabIndex={0}
      title={info.description}
      onPointerEnter={refresh}
      onFocus={refresh}
      className={cn(
        'inline-flex items-center gap-2 rounded-full text-[11px] whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-volta',
        TONE[info.state],
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          'size-[7px] shrink-0 rounded-full bg-current',
          info.state === 'live' && 'shadow-[0_0_8px_currentColor]',
        )}
      />
      <span aria-hidden className="hidden sm:inline">
        {info.label}
      </span>
      <span className="sr-only">{info.description}</span>
    </span>
  )
}
