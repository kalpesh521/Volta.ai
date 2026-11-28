import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

export type BadgeTone = 'neutral' | 'orange' | 'green' | 'red' | 'yellow'

const tones: Record<BadgeTone, string> = {
  neutral: 'border-line bg-surface-2/70 text-ink-2',
  orange: 'border-volta/35 bg-volta/12 text-accent-ink',
  green: 'border-success/35 bg-success/12 text-success',
  red: 'border-danger/40 bg-danger/12 text-danger',
  yellow: 'border-solar/40 bg-solar/12 text-accent-ink',
}

export function Badge({
  tone = 'neutral',
  dot,
  className,
  children,
}: {
  tone?: BadgeTone
  dot?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-[9px] py-[4px] text-[10px] font-medium whitespace-nowrap',
        tones[tone],
        className,
      )}
    >
      {dot && (
        <span className="relative flex size-1.5">
          <span className="absolute inset-0 animate-ping rounded-full bg-current opacity-60" />
          <span className="relative size-1.5 rounded-full bg-current" />
        </span>
      )}
      {children}
    </span>
  )
}

export function SampleBadge({ className }: { className?: string }) {
  return (
    <Badge tone="neutral" className={cn('font-mono uppercase tracking-[0.06em]', className)}>
      Sample data
    </Badge>
  )
}
