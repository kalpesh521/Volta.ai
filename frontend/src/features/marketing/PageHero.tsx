import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

type PageHeroProps = {
  eyebrow: string
  title: ReactNode
  body: ReactNode
  /** Buttons under the copy. */
  actions?: ReactNode
  /** Optional visual on the right (desktop) / below (mobile). */
  aside?: ReactNode
  className?: string
}

/** Top section shared by marketing pages: same width, gutters and type scale as the landing page. */
export function PageHero({ eyebrow, title, body, actions, aside, className }: PageHeroProps) {
  return (
    <section className={cn('relative overflow-hidden', className)}>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-[560px] bg-[radial-gradient(ellipse_at_70%_0%,rgba(255,106,19,0.14),transparent_55%),radial-gradient(ellipse_at_0%_20%,rgba(255,199,44,0.07),transparent_45%)]"
      />
      <div
        className={cn(
          'relative mx-auto grid max-w-[1440px] items-center gap-12 px-4 pt-14 pb-16 sm:px-8 lg:px-12 lg:pt-20 lg:pb-24',
          aside && 'lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]',
        )}
      >
        <div>
          <p className="eyebrow">{eyebrow}</p>
          <h1 className="mt-4 max-w-[780px] font-display text-[40px] leading-[1.02] font-semibold tracking-[-0.035em] text-balance text-ink sm:text-[56px] lg:text-[64px]">
            {title}
          </h1>
          <div className="mt-5 max-w-[620px] text-[16px] leading-relaxed text-ink-2 sm:text-[17px]">
            {body}
          </div>
          {actions && <div className="mt-8 flex flex-wrap gap-3">{actions}</div>}
        </div>
        {aside && <div className="relative">{aside}</div>}
      </div>
    </section>
  )
}
