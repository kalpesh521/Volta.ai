import type { ComponentPropsWithRef, ReactNode } from 'react'
import { cn } from '@/lib/cn'

type CardProps = ComponentPropsWithRef<'section'> & {
  title?: ReactNode
  action?: ReactNode
  bodyClassName?: string
  /** The title's heading level; h3 when the card sits under a section heading. */
  titleAs?: 'h2' | 'h3'
}

export function Card({
  title,
  action,
  className,
  bodyClassName,
  titleAs: Heading = 'h2',
  children,
  ...props
}: CardProps) {
  return (
    <section className={cn('app-card flex min-w-0 flex-col p-[18px]', className)} {...props}>
      {(title || action) && (
        <header className="mb-[15px] flex items-center justify-between gap-3">
          {title && <Heading className="text-[13px] font-semibold text-ink">{title}</Heading>}
          {action}
        </header>
      )}
      <div className={cn('min-w-0 flex-1', bodyClassName)}>{children}</div>
    </section>
  )
}
