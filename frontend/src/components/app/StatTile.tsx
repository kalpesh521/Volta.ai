import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { Skeleton } from './States'

type StatTileProps = {
  label: string
  value: ReactNode
  unit?: string
  /** Shown after the value and unit, e.g. an "est." marker. */
  badge?: ReactNode
  footer?: ReactNode
  footerTone?: 'green' | 'muted' | 'orange' | 'red'
  icon?: ReactNode
  loading?: boolean
  className?: string
}

const footerTones = {
  green: 'text-success-ink',
  muted: 'text-mute',
  orange: 'text-accent-ink',
  red: 'text-danger-ink',
}

export function StatTile({
  label,
  value,
  unit,
  badge,
  footer,
  footerTone = 'green',
  icon,
  loading,
  className,
}: StatTileProps) {
  return (
    <div className={cn('app-card relative flex min-h-[112px] flex-col p-4', className)}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-[10px] tracking-[0.08em] text-mute uppercase">{label}</p>
        {icon && <span className="text-ink-2 [&_svg]:size-5">{icon}</span>}
      </div>
      {loading ? (
        <Skeleton className="mt-3 h-7 w-24" />
      ) : (
        <p className="mt-2 font-mono text-[26px] leading-none font-semibold tracking-[-0.4px] text-ink tabular">
          {value}
          {unit && <span className="ml-1.5 text-[12px] font-normal text-mute">{unit}</span>}
          {badge}
        </p>
      )}
      {footer && <p className={cn('mt-auto pt-3 text-[10px]', footerTones[footerTone])}>{footer}</p>}
    </div>
  )
}
