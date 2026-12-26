import { ESTIMATED_LABEL, ESTIMATED_TEXT } from '@/features/energy/estimated'
import { cn } from '@/lib/cn'

/**
 * A small "est." tag beside a value the connector worked out from the inverter's other readings, with the reason on
 * hover and for screen readers. Renders nothing when `show` is false, so callers can pass the flag straight through.
 */
export function Estimated({ show = true, className }: { show?: boolean; className?: string }) {
  if (!show) return null
  return (
    <span
      title={ESTIMATED_TEXT}
      className={cn(
        'ml-1.5 inline-block cursor-help rounded border border-line px-1 align-middle font-sans text-[9px] leading-[14px] font-medium tracking-normal text-mute normal-case',
        className,
      )}
    >
      <span aria-hidden>{ESTIMATED_LABEL}</span>
      <span className="sr-only">{ESTIMATED_TEXT}</span>
    </span>
  )
}
