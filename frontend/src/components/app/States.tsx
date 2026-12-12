import type { ReactNode } from 'react'
import { AlertIcon } from '@/components/ui/icons'
import { Button } from '@/components/ui/Button'
import { cn } from '@/lib/cn'

export function Skeleton({ className }: { className?: string }) {
  return <span aria-hidden className={cn('shimmer block rounded-md bg-surface-2/80', className)} />
}

export function EmptyState({
  icon,
  title,
  body,
  action,
  className,
}: {
  icon?: ReactNode
  title: string
  body?: string
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center justify-center gap-2 px-4 py-8 text-center', className)}>
      {icon && (
        <span className="mb-1 grid size-10 place-items-center rounded-full bg-surface-2 text-accent-ink [&_svg]:size-5">
          {icon}
        </span>
      )}
      <p className="text-[13px] font-medium text-ink">{title}</p>
      {body && <p className="max-w-[320px] text-[12px] text-mute">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
  className,
}: {
  message: string
  onRetry?: () => void
  className?: string
}) {
  return (
    <div
      role="alert"
      className={cn('flex flex-col items-center justify-center gap-2 px-4 py-6 text-center', className)}
    >
      <span className="grid size-9 place-items-center rounded-full bg-danger/12 text-danger-ink [&_svg]:size-4">
        <AlertIcon />
      </span>
      <p className="max-w-[320px] text-[12px] text-ink-2">{message}</p>
      {onRetry && (
        <Button size="xs" variant="subtle" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        'inline-block size-4 animate-spin rounded-full border-2 border-current border-r-transparent',
        className,
      )}
    />
  )
}
