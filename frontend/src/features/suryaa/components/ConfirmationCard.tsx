import { useEffect, useState } from 'react'
import type { ActionProposal } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Button } from '@/components/ui/Button'
import { CheckIcon, LockIcon } from '@/components/ui/icons'
import { useActionDecision, useActionOutcome } from '../queries'
import { proposalUpdated } from '../suryaaSlice'
import { actionTitle, checkRows, confirmLabel, outcomeNotice, remainingFraction, remainingMs } from './confirmation'

export function ConfirmationCard({
  proposal,
  householdId,
}: {
  proposal: ActionProposal
  /** The home the answer was about, so the decision is never sent against another home. */
  householdId?: string | null
}) {
  const dispatch = useAppDispatch()
  const [now, setNow] = useState(() => Date.now())
  // The ring spans the window as it was when the card first appeared, so it always ends exactly at the server's deadline.
  const [windowMs] = useState(() => remainingMs(proposal.expires_at, Date.now()))
  const remaining = remainingMs(proposal.expires_at, now)
  const awaiting = proposal.status === 'awaiting_confirmation' && remaining > 0

  useEffect(() => {
    if (!awaiting) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [awaiting])

  const decide = useActionDecision(proposal, householdId)
  // A sent action is re-read until the device answers, and the thread keeps the answer.
  const outcome = useActionOutcome(proposal, householdId)
  const latest = outcome.data
  useEffect(() => {
    if (latest && latest.status !== proposal.status) dispatch(proposalUpdated(latest))
  }, [dispatch, latest, proposal.status])
  const notice = outcomeNotice(proposal.status)
  const decideAction = (confirmed: boolean) =>
    decide.mutate(confirmed, { onSuccess: (next) => dispatch(proposalUpdated(next)) })

  const blocked = proposal.status === 'rejected'
  const expired =
    proposal.status === 'expired' || (proposal.status === 'awaiting_confirmation' && remaining === 0)
  const circumference = 2 * Math.PI * 16
  const action = actionTitle(proposal.command, proposal.device, proposal.level_percent)
  const rows = checkRows(proposal.checks)

  return (
    <section
      aria-label="Device action confirmation"
      className="rounded-[14px] border border-volta/50 bg-volta/[0.05] p-4"
    >
      <div className="flex items-start gap-4">
        {awaiting && (
          <svg
            viewBox="0 0 40 40"
            className="size-11 shrink-0"
            role="timer"
            aria-label={`${Math.ceil(remaining / 1000)} seconds left`}
          >
            <circle cx="20" cy="20" r="16" fill="none" stroke="var(--color-surface-2)" strokeWidth="3" />
            <circle
              cx="20"
              cy="20"
              r="16"
              fill="none"
              stroke="#FF6A13"
              strokeWidth="3"
              strokeLinecap="round"
              strokeDasharray={`${remainingFraction(remaining, windowMs) * circumference} ${circumference}`}
              transform="rotate(-90 20 20)"
            />
            <text x="20" y="24" textAnchor="middle" className="fill-ink font-mono text-[10px]">
              {Math.ceil(remaining / 1000)}
            </text>
          </svg>
        )}
        <div className="min-w-0 flex-1">
          <p className="text-[13px] font-semibold text-ink first-letter:uppercase">{action}</p>
          {proposal.duration_minutes && (
            <p className="text-[11px] text-mute">For {proposal.duration_minutes} min</p>
          )}
          <p className={`mt-1 text-[12px] ${proposal.status === 'failed' ? 'text-danger-ink' : 'text-ink-2'}`}>
            {proposal.message}
          </p>
        </div>
      </div>
      {rows.length > 0 && (
        <ul className="mt-3 grid gap-1.5 text-[12px]" aria-label="Safety checks">
          {rows.map((row) => (
            <li key={row.key} className="flex items-center gap-2 text-ink-2">
              {row.outcome === 'ok' ? (
                <CheckIcon size={13} className="text-success-ink" />
              ) : (
                <LockIcon size={13} className="text-danger-ink" />
              )}
              <span className={row.outcome === 'failed' ? 'text-danger-ink' : undefined}>
                {row.label}
                {row.outcome === 'failed' && <span className="sr-only"> (did not pass)</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      {blocked && (
        <p className="mt-3 text-[12px] text-danger-ink">
          Blocked for safety. Nothing was sent to the device.
        </p>
      )}
      {expired && (
        <p className="mt-3 text-[12px] text-accent-ink">
          Confirmation expired for your safety. Ask again to continue.
        </p>
      )}
      {decide.isError && <p className="mt-3 text-[12px] text-danger-ink">{errorMessage(decide.error)}</p>}
      {notice && (
        <p
          role="status"
          className={`mt-3 text-[12px] ${
            notice.tone === 'danger' ? 'text-danger-ink' : notice.tone === 'success' ? 'text-success-ink' : 'text-ink-2'
          }`}
        >
          {notice.text}
        </p>
      )}
      {awaiting && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            size="sm"
            className="rounded-[9px]"
            disabled={decide.isPending}
            onClick={() => decideAction(true)}
          >
            {confirmLabel(proposal.command, proposal.level_percent)}
          </Button>
          <Button size="sm" variant="subtle" disabled={decide.isPending} onClick={() => decideAction(false)}>
            No, cancel
          </Button>
        </div>
      )}
      <p className="mt-3 flex items-center gap-1.5 text-[11px] text-mute">
        <LockIcon size={11} />
        Suryaa never switches anything without your confirmation.
      </p>
    </section>
  )
}
