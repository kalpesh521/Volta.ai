import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

type Tone = 'neutral' | 'solar' | 'success' | 'danger' | 'volta'

const dots: Record<Tone, string> = {
  neutral: 'bg-steel',
  solar: 'bg-solar',
  success: 'bg-success',
  danger: 'bg-danger',
  volta: 'bg-volta',
}

export function Pill({
  tone = 'neutral',
  live = false,
  className,
  children,
}: {
  tone?: Tone
  live?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-2 rounded-full border border-line bg-chip px-3 py-1 text-[12px] text-ink-2 backdrop-blur-md',
        className,
      )}
    >
      <span className="relative flex size-1.5">
        {live && <span className={cn('absolute inset-0 animate-ping rounded-full opacity-70', dots[tone])} />}
        <span className={cn('relative size-1.5 rounded-full', dots[tone])} />
      </span>
      {children}
    </span>
  )
}
