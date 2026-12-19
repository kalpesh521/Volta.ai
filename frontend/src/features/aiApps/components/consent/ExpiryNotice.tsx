import { cn } from '@/lib/cn'
import { AI_APPS_COPY } from '../../copy'
import { EXPIRY_WARNING_MS, formatCountdown } from '../../view'

/**
 * Time left to decide. The ticking number is not a live region (it would be read out every second); the
 * time-up message is an alert.
 */
export function ExpiryNotice({ remainingMs }: { remainingMs: number }) {
  if (remainingMs <= 0) {
    return (
      <p role="alert" className="text-[12px] font-medium text-danger-ink">
        {AI_APPS_COPY.consent.timeUp}
      </p>
    )
  }
  return (
    <p
      className={cn(
        'text-[12px]',
        remainingMs <= EXPIRY_WARNING_MS ? 'font-medium text-accent-ink' : 'text-mute',
      )}
    >
      This request expires in <span className="font-mono tabular-nums">{formatCountdown(remainingMs)}</span>.
    </p>
  )
}
