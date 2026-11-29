import { useEffect, useState } from 'react'
import { freshness } from '@/features/energy/freshness'
import { useLiveSocketStatus } from '@/features/energy/liveSocketContext'
import { useHomeTimeZone, useLiveEnergy } from '@/features/energy/queries'
import { cn } from '@/lib/cn'

const TONE = {
  live: 'text-success',
  stale: 'text-accent-ink',
  offline: 'text-danger',
  waiting: 'text-mute',
} as const

/**
 * "● Live" while readings are fresh, "Data 2 min old" (amber) when late, "Offline · last data 09:14" (red).
 * The text only re-renders when the wording changes (no per-second tick); the exact age is in the tooltip and the
 * screen-reader text, refreshed on hover/focus. Deliberately not an aria-live region.
 */
export function FreshnessBadge({ className }: { className?: string }) {
  const { data: live } = useLiveEnergy()
  const socket = useLiveSocketStatus()
  const timeZone = useHomeTimeZone()
  const [now, setNow] = useState(() => Date.now())

  const readingAt = live ? Date.parse(live.timestamp) : NaN
  const lastDataAt = socket.lastMessageAt ?? (Number.isNaN(readingAt) ? null : readingAt)
  const info = freshness({ lastDataAt, now, socketStatus: socket.status, timeZone })
  const delay = info.nextChangeInMs

  useEffect(() => {
    if (delay === null) return
    const id = setTimeout(() => setNow(Date.now()), delay)
    return () => clearTimeout(id)
  }, [delay])

  const refresh = () => setNow(Date.now())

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
