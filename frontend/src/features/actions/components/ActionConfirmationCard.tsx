import { useEffect, useEffectEvent, useId, useState } from 'react'
import type { ActionProposal } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { Button } from '@/components/ui/Button'
import { AlertIcon, CheckIcon, LockIcon } from '@/components/ui/icons'
import {
  actionTitle,
  checkRows,
  confirmLabel,
  outcomeNotice,
  remainingFraction,
  remainingMs,
} from '../confirmation'
import { originParts, provenanceWarning, requestQuote } from '../proposalView'
import { useActionDecision, useActionOutcome } from '../queries'

/**
 * Confirm or reject one device action, whatever created it (Ask Suryaa or an outside assistant over MCP).
 * The card holds no copy of the proposal: every newer server copy (the decision's answer, or the device's outcome
 * while it is queued) goes to `onChange`, and the owner passes it back in as `proposal`.
 */
export function ActionConfirmationCard({
  proposal,
  householdId,
  onChange,
  onExpire,
  showOrigin = true,
}: {
  proposal: ActionProposal
  /** The home the proposal was made for, so the decision is never sent against another home. */
  householdId?: string | null
  onChange?: (next: ActionProposal) => void
  /** Called once when the countdown reaches zero without a decision. */
  onExpire?: () => void
  /** Show who asked and what they wrote. Off inside the chat, where the question is right above the card. */
  showOrigin?: boolean
}) {
  const [now, setNow] = useState(() => Date.now())
  // The ring spans the window as it was when the card first appeared, so it always ends exactly at the server's deadline.
  const [windowMs] = useState(() => remainingMs(proposal.expires_at, Date.now()))
  const remaining = remainingMs(proposal.expires_at, now)
  const awaiting = proposal.status === 'awaiting_confirmation' && remaining > 0
  const warningId = useId()

  useEffect(() => {
    if (!awaiting) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [awaiting])

  const emitChange = useEffectEvent((next: ActionProposal) => onChange?.(next))
  const emitExpire = useEffectEvent(() => onExpire?.())

  const decide = useActionDecision(proposal, householdId)
  // A sent action is re-read until the device answers, and the owner keeps the answer.
  const outcome = useActionOutcome(proposal, householdId)
  const latest = outcome.data
  useEffect(() => {
    if (latest && latest.status !== proposal.status) emitChange(latest)
  }, [latest, proposal.status])
  const notice = outcomeNotice(proposal.status)
  const decideAction = (confirmed: boolean) => decide.mutate(confirmed, { onSuccess: (next) => onChange?.(next) })

  const blocked = proposal.status === 'rejected'
  const expired =
    proposal.status === 'expired' || (proposal.status === 'awaiting_confirmation' && remaining === 0)
  const timedOut = proposal.status === 'awaiting_confirmation' && remaining === 0
  useEffect(() => {
    if (timedOut) emitExpire()
  }, [timedOut])

  const circumference = 2 * Math.PI * 16
  const action = actionTitle(proposal.command, proposal.device, proposal.level_percent)
  const rows = checkRows(proposal.checks)
  const origin = originParts(proposal)
  const quote = requestQuote(proposal)
  // Only while it can still be confirmed: once decided or expired, the warning has done its job.
  const warning = awaiting ? provenanceWarning(proposal) : null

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
          {showOrigin && (
            <p className="mt-1 text-[11px] text-mute">
              {origin.lead}
              {origin.name && (
                <>
                  {' '}
                  <strong className="font-semibold text-ink-2">{origin.name}</strong>
                </>
              )}
              {origin.tail && ` ${origin.tail}`}
            </p>
          )}
          {showOrigin && quote && (
            <p className="mt-1 text-[12px] break-words text-ink-2">
              Asked: <q className="text-ink">{quote}</q>
            </p>
          )}
          <p className={`mt-1 text-[12px] ${proposal.status === 'failed' ? 'text-danger-ink' : 'text-ink-2'}`}>
            {proposal.message}
          </p>
        </div>
      </div>
      {warning && (
        <div
          id={warningId}
          className="mt-3 rounded-[11px] border border-solar/50 bg-solar/10 p-3 text-[12px] text-ink-2"
        >
          <p className="flex items-start gap-2 text-ink">
            <AlertIcon size={14} className="mt-px shrink-0 text-solar-ink" />
            <span>
              <strong className="font-semibold text-accent-ink">Check before you confirm:</strong> {warning.summary}
            </span>
          </p>
          {warning.reasons.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-9" aria-label="Why Volta is asking you to check">
              {warning.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
          {warning.documents.length > 0 && (
            <div className="mt-2 pl-6">
              <p className="text-[11px] text-mute">Documents read before the request</p>
              <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="Documents read before the request">
                {warning.documents.map((doc) => (
                  <li
                    key={doc}
                    className="max-w-full truncate rounded-full border border-line bg-surface-2/70 px-2 py-0.5 text-[11px] text-ink-2"
                    title={doc}
                  >
                    {doc}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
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
            // A screen reader hears the provenance warning together with the button, not only if it reads the card.
            aria-describedby={warning ? warningId : undefined}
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
        {proposal.origin === 'mcp'
          ? 'Outside assistants can only ask. Nothing switches until you confirm here.'
          : 'Suryaa never switches anything without your confirmation.'}
      </p>
    </section>
  )
}
