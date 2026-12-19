import { useEffect, useRef, type ReactNode } from 'react'
import { cn } from '@/lib/cn'

/**
 * The page heading, focused when it mounts so screen-reader and keyboard users start at the top of each state
 * (loading → form → result) of a page they arrived at from another app.
 */
export function FocusHeading({ children, className }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLHeadingElement>(null)
  useEffect(() => ref.current?.focus(), [])
  return (
    <h1
      ref={ref}
      tabIndex={-1}
      className={cn(
        'font-display text-[20px] leading-snug font-semibold tracking-[-0.02em] text-ink outline-none sm:text-[22px]',
        className,
      )}
    >
      {children}
    </h1>
  )
}
