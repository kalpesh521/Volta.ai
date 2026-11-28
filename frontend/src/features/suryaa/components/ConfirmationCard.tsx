import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { assistantApi, type ActionProposal } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Button } from '@/components/ui/Button'
import { CheckIcon, LockIcon } from '@/components/ui/icons'
import { proposalUpdated } from '../suryaaSlice'

const WINDOW_MS = 120_000

export function ConfirmationCard({ proposal }: { proposal: ActionProposal }) {
  const dispatch = useAppDispatch()
  const deadline = proposal.expires_at ? new Date(proposal.expires_at).getTime() : null
  const [now, setNow] = useState(() => Date.now())
  const remaining = deadline ? Math.max(0, deadline - now) : 0
  const awaiting = proposal.status === 'awaiting_confirmation' && remaining > 0

  useEffect(() => {
    if (!awaiting) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [awaiting])

  const decide = useMutation({
    mutationFn: (confirmed: boolean) =>
      confirmed
        ? assistantApi.confirmAction(proposal.proposal_id, true)
        : assistantApi.rejectAction(proposal.proposal_id),
    onSuccess: (next) => dispatch(proposalUpdated(next)),
  })

  const blocked = proposal.status === 'rejected'
  const expired =
    proposal.status === 'expired' || (proposal.status === 'awaiting_confirmation' && remaining === 0)
  const circumference = 2 * Math.PI * 16
  const action = `${proposal.command?.replaceAll('_', ' ') ?? 'Change'} ${proposal.device?.replaceAll('_', ' ') ?? 'device'}`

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
              strokeDasharray={`${(remaining / WINDOW_MS) * circumference} ${circumference}`}
              transform="rotate(-90 20 20)"
            />
            <text x="20" y="24" textAnchor="middle" className="fill-ink font-mono text-[10px]">
              {Math.ceil(remaining / 1000)}
            </text>
          </svg>
        )}
        <div className="min-w-0 flex-1">
          <p className="text-[13px] font-semibold text-ink capitalize">{action}</p>
          {proposal.duration_minutes && (
            <p className="text-[11px] text-mute">For {proposal.duration_minutes} min</p>
          )}
          <p className="mt-1 text-[12px] text-ink-2">{proposal.message}</p>
        </div>
      </div>
      {Object.keys(proposal.checks).length > 0 && (
        <ul className="mt-3 grid gap-1.5 text-[12px]">
          {Object.entries(proposal.checks).map(([name, passed]) => (
            <li key={name} className="flex items-center gap-2 text-ink-2">
              {passed ? (
                <CheckIcon size={13} className="text-success" />
              ) : (
                <LockIcon size={13} className="text-danger" />
              )}
              {name.replaceAll('_', ' ')}
            </li>
          ))}
        </ul>
      )}
      {blocked && (
        <p className="mt-3 text-[12px] text-danger">
          Blocked: {proposal.reasons.join(' ') || 'safety checks did not pass.'}
        </p>
      )}
      {expired && (
        <p className="mt-3 text-[12px] text-accent-ink">
          Confirmation expired for your safety. Ask again to continue.
        </p>
      )}
      {decide.isError && <p className="mt-3 text-[12px] text-danger">{errorMessage(decide.error)}</p>}
      {['queued', 'applied'].includes(proposal.status) && (
        <p className="mt-3 text-[12px] text-success">Done. The command was sent.</p>
      )}
      {awaiting && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            size="sm"
            className="rounded-[9px]"
            disabled={decide.isPending}
            onClick={() => decide.mutate(true)}
          >
            Yes, {proposal.command === 'turn_off' ? 'turn it off' : 'turn it on'}
          </Button>
          <Button size="sm" variant="subtle" disabled={decide.isPending} onClick={() => decide.mutate(false)}>
            No, cancel
          </Button>
        </div>
      )}
    </section>
  )
}
