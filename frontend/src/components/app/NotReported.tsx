import { NOT_REPORTED, NOT_REPORTED_DASH } from '@/features/energy/reported'
import { cn } from '@/lib/cn'

/** A dash for a value the inverter does not report, with the reason on hover and for screen readers. */
export function NotReported({ className }: { className?: string }) {
  return (
    <span title={NOT_REPORTED} className={cn('cursor-help text-mute', className)}>
      <span aria-hidden>{NOT_REPORTED_DASH}</span>
      <span className="sr-only">{NOT_REPORTED}</span>
    </span>
  )
}
