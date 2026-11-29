import type { ReactNode } from 'react'
import { GlassCard } from '@/components/ui/GlassCard'
import { cn } from '@/lib/cn'

type CardShellProps = { title?: string; aside?: ReactNode; className?: string; children: ReactNode }

export function CardShell({ title, aside, className, children }: CardShellProps) {
  return (
    <GlassCard className={cn('w-full p-5', className)}>
      {(title || aside) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
          {title && <p className="text-[13px] font-medium text-ink">{title}</p>}
          {aside}
        </div>
      )}
      {children}
    </GlassCard>
  )
}

export function Metric({
  label,
  value,
  unit,
  tone,
}: {
  label: string
  value: string
  unit?: string
  tone?: 'solar' | 'volta' | 'grid' | 'load'
}) {
  const dot = { solar: 'bg-solar', volta: 'bg-volta', grid: 'bg-silver', load: 'bg-ink' }
  return (
    <div className="min-w-0">
      <p className="flex items-center gap-1.5 text-[11px] tracking-[0.04em] text-mute uppercase">
        {tone && <span className={cn('size-1.5 rounded-full', dot[tone])} />}
        {label}
      </p>
      <p className="mt-1 font-mono text-[22px] leading-none text-ink tabular">
        {value}
        {unit && <span className="ml-1 text-[12px] text-mute">{unit}</span>}
      </p>
    </div>
  )
}

export function Footnote({ children }: { children: ReactNode }) {
  return <p className="mt-4 text-[11px] text-mute">{children}</p>
}
