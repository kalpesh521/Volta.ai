import { Link } from 'react-router'
import { ButtonLink } from '@/components/ui/Button'
import { AlertIcon, PowerIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { actionTitle } from '../confirmation'
import { originText, pendingLabel, provenanceWarning } from '../proposalView'
import { useActivePendingActions } from '../queries'

/** Top bar shortcut to the actions page; renders nothing while no action is waiting for the active home. */
export function PendingActionsIndicator({ className }: { className?: string }) {
  const { data } = useActivePendingActions()
  const count = data?.length ?? 0
  if (!count) return null
  const label = pendingLabel(count)
  return (
    <Link
      to="/app/actions"
      aria-label={`${label} for your confirmation`}
      title={`${label} for your confirmation`}
      className={cn(
        'inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border border-volta/45 bg-volta/12 px-2.5 text-[12px] font-medium text-accent-ink transition-colors hover:border-volta hover:bg-volta/20 sm:px-3',
        className,
      )}
    >
      <PowerIcon size={15} />
      <span aria-hidden className="font-mono tabular-nums sm:hidden">
        {count}
      </span>
      <span aria-hidden className="hidden sm:inline">
        {label}
      </span>
    </Link>
  )
}

/** Overview banner: shown only while at least one action waits for the active home. */
export function PendingActionsBanner() {
  const { data } = useActivePendingActions()
  const pending = data ?? []
  if (!pending.length) return null
  const first = pending[0]!
  const warned = pending.some((p) => provenanceWarning(p))
  const headline =
    pending.length === 1
      ? 'An action is waiting for your confirmation'
      : `${pending.length} actions are waiting for your confirmation`
  return (
    <section
      aria-label="Actions waiting for confirmation"
      className={cn(
        'flex flex-col gap-3 rounded-[14px] border px-4 py-3 sm:flex-row sm:items-center sm:justify-between',
        warned ? 'border-solar/55 bg-solar/10' : 'border-volta/45 bg-volta/[0.07]',
      )}
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-volta/15 text-accent-ink">
          {warned ? <AlertIcon size={16} /> : <PowerIcon size={16} />}
        </span>
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-ink">{headline}</p>
          <p className="mt-0.5 truncate text-[12px] text-ink-2">
            {actionTitle(first.command, first.device, first.level_percent)}
            {' · '}
            {originText(first)}
            {warned && <span className="text-accent-ink"> · check before you confirm</span>}
          </p>
        </div>
      </div>
      <ButtonLink href="/app/actions" size="xs" className="shrink-0 self-start sm:self-auto">
        Review
      </ButtonLink>
    </section>
  )
}
