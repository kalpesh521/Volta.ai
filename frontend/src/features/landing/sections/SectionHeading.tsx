import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

type SectionHeadingProps = {
  eyebrow: string
  title: ReactNode
  body?: string
  align?: 'left' | 'center'
  className?: string
}

export function SectionHeading({ eyebrow, title, body, align = 'left', className }: SectionHeadingProps) {
  return (
    <div className={cn('max-w-[720px]', align === 'center' && 'mx-auto text-center', className)}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="mt-4 font-display text-[32px] leading-[1.05] font-semibold tracking-[-0.03em] text-balance text-ink sm:text-[44px] lg:text-[52px]">
        {title}
      </h2>
      {body && <p className="mt-5 text-[16px] leading-relaxed text-ink-2">{body}</p>}
    </div>
  )
}

export function Section({
  id,
  className,
  children,
}: {
  id?: string
  className?: string
  children: ReactNode
}) {
  return (
    <section id={id} className={cn('mx-auto max-w-[1440px] px-4 py-20 sm:px-8 lg:px-12 lg:py-32', className)}>
      {children}
    </section>
  )
}
