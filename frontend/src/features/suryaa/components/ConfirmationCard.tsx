import type { ActionProposal } from '@/api/endpoints/assistant'
import { useAppDispatch } from '@/app/hooks'
import { ActionConfirmationCard } from '@/features/actions/components/ActionConfirmationCard'
import { proposalUpdated } from '../suryaaSlice'

/** The chat's confirmation card: the shared card, with every newer copy of the proposal kept in the thread. */
export function ConfirmationCard({
  proposal,
  householdId,
}: {
  proposal: ActionProposal
  /** The home the answer was about, so the decision is never sent against another home. */
  householdId?: string | null
}) {
  const dispatch = useAppDispatch()
  return (
    <ActionConfirmationCard
      proposal={proposal}
      householdId={householdId}
      showOrigin={false}
      onChange={(next) => dispatch(proposalUpdated(next))}
    />
  )
}
