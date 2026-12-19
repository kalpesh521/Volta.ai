import { useState } from 'react'
import type { ActionProposal } from '@/api/endpoints/assistant'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { CheckIcon, PowerIcon } from '@/components/ui/icons'
import { ActionConfirmationCard } from '@/features/actions/components/ActionConfirmationCard'
import { actionTitle } from '@/features/actions/confirmation'
import {
  effectiveStatus,
  mergePending,
  originShort,
  proposalTime,
  requestQuote,
  statusBadge,
} from '@/features/actions/proposalView'
import { useInvalidateActions, usePendingActions, useRecentActions } from '@/features/actions/queries'
import { useHousehold } from '@/features/household/useHousehold'
import { formatDay, formatTime } from '@/lib/dates'

export default function ActionsPage() {
  const householdId = useHousehold()
  return (
    <>
      <PageHeader
        title="Device actions"
        subtitle="Actions that Suryaa or a connected AI assistant asked to take. Nothing switches until you confirm it here."
      />
      <div className="flex flex-col gap-[14px]">
        {/* Keyed by home: switching homes drops the cards this page was holding for the previous one. */}
        <WaitingSection key={householdId ?? 'primary'} householdId={householdId} />
        <RecentSection householdId={householdId} />
      </div>
    </>
  )
}

function WaitingSection({ householdId }: { householdId: string | null }) {
  const pending = usePendingActions(householdId)
  const invalidate = useInvalidateActions()
  const [held, setHeld] = useState<Record<string, ActionProposal>>({})
  const hold = (next: ActionProposal) => setHeld((prev) => ({ ...prev, [next.proposal_id]: next }))
  const rows = mergePending(pending.data ?? [], held)
  const waiting = rows.filter((p) => p.status === 'awaiting_confirmation').length

  return (
    <Card
      title="Waiting for you"
      aria-label="Actions waiting for your confirmation"
      action={waiting > 0 && <Badge tone="orange">{waiting} waiting</Badge>}
    >
      {pending.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : pending.isError && !rows.length ? (
        <ErrorState message={errorMessage(pending.error)} onRetry={() => void pending.refetch()} />
      ) : !rows.length ? (
        <EmptyState
          icon={<CheckIcon />}
          title="Nothing is waiting for your confirmation"
          body="When Suryaa or a connected assistant asks to switch a device, it shows up here for you to confirm."
        />
      ) : (
        <ul className="grid gap-[14px] lg:grid-cols-2">
          {rows.map((proposal) => (
            <li key={proposal.proposal_id} className="min-w-0">
              <ActionConfirmationCard
                proposal={proposal}
                householdId={householdId}
                onChange={hold}
                onExpire={() => {
                  // Keep the card on screen as expired; the server has already dropped it from the pending list.
                  hold({ ...proposal, status: 'expired' })
                  void invalidate()
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function RecentSection({ householdId }: { householdId: string | null }) {
  const recent = useRecentActions(householdId)
  const rows = recent.data ?? []

  return (
    <Card title="Recent" aria-label="Recent device actions">
      {recent.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : recent.isError ? (
        <ErrorState message={errorMessage(recent.error)} onRetry={() => void recent.refetch()} />
      ) : !rows.length ? (
        <EmptyState icon={<PowerIcon />} title="No device actions yet" />
      ) : (
        <ul className="divide-y divide-line">
          {rows.map((proposal) => (
            <RecentRow key={proposal.proposal_id} proposal={proposal} />
          ))}
        </ul>
      )}
    </Card>
  )
}

function RecentRow({ proposal }: { proposal: ActionProposal }) {
  const badge = statusBadge(effectiveStatus(proposal))
  const time = proposalTime(proposal)
  const quote = requestQuote(proposal)
  return (
    <li className="flex items-start justify-between gap-3 py-2.5 text-[12px]">
      <div className="min-w-0">
        <p className="font-medium text-ink">{actionTitle(proposal.command, proposal.device, proposal.level_percent)}</p>
        <p className="mt-0.5 truncate text-mute" title={quote ?? undefined}>
          {originShort(proposal)}
          {proposal.origin === 'mcp' && ' · MCP'}
          {quote && <> · “{quote}”</>}
        </p>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <Badge tone={badge.tone}>{badge.label}</Badge>
        {time && (
          <time dateTime={time} className="font-mono text-[10px] text-mute">
            {formatDay(time)} {formatTime(time)}
          </time>
        )}
      </div>
    </li>
  )
}
