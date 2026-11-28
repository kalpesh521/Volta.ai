import type { ReactNode } from 'react'

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow = 'Volta energy intelligence',
}: {
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  eyebrow?: string
}) {
  return (
    <header className="mb-[22px] flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <p className="text-[10px] font-medium tracking-[0.14em] text-eyebrow uppercase">{eyebrow}</p>
        <h1 className="mt-2 font-display text-[24px] leading-[1.1] font-[650] tracking-[-1px] text-ink sm:text-[29px]">
          {title}
        </h1>
        {subtitle && <p className="mt-2 text-[12px] text-mute">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}
