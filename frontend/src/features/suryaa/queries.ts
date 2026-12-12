import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { assistantApi, type ActionProposal } from '@/api/endpoints/assistant'
import { ApiError } from '@/api/errors'
import { request } from '@/api/http'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'
import { OUTCOME_POLL_MS, shouldPollOutcome } from './components/confirmation'

export const isHistoryDisabled = (error: unknown) => error instanceof ApiError && error.code === 'history_disabled'

/** The active home's stored conversations (the server filters by home, so a busy home cannot crowd out another). */
export function useConversations() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.conversationsFor(householdId),
    queryFn: () => assistantApi.conversationsForHome(householdId),
    retry: (count, error) => !isHistoryDisabled(error) && count < 1,
  })
}

export function useDeleteConversation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => assistantApi.deleteConversation(id),
    // Prefix match: refreshes every home's list and the unscoped one.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk.conversations }),
  })
}

/**
 * Confirm or reject a device action. The proposal's own home is sent (falling back to the active home) so a
 * proposal made for one home is never resolved against another.
 */
export function useActionDecision(proposal: Pick<ActionProposal, 'proposal_id'>, proposalHouseholdId?: string | null) {
  const activeHouseholdId = useHousehold()
  const householdId = proposalHouseholdId ?? activeHouseholdId
  return useMutation({
    mutationFn: (confirmed: boolean) =>
      confirmed
        ? assistantApi.confirmAction(proposal.proposal_id, true, householdId)
        : assistantApi.rejectAction(proposal.proposal_id, householdId),
  })
}

/**
 * While an action is `queued`, re-read it until the device answers: the backend moves it to `applied` or `failed` from
 * the device's own acknowledgement (or to `failed` when none arrives in time). Returns the latest server copy.
 */
export function useActionOutcome(
  proposal: Pick<ActionProposal, 'proposal_id' | 'status'>,
  proposalHouseholdId?: string | null,
) {
  const activeHouseholdId = useHousehold()
  const householdId = proposalHouseholdId ?? activeHouseholdId
  const [startedAt] = useState(() => Date.now())
  return useQuery({
    queryKey: ['assistant', 'action', proposal.proposal_id, householdId],
    queryFn: () =>
      request<ActionProposal>(`/assistant/actions/${proposal.proposal_id}`, {
        query: householdId ? { household_id: householdId } : undefined,
      }),
    enabled: proposal.status === 'queued',
    refetchInterval: (query) =>
      shouldPollOutcome(query.state.data?.status ?? proposal.status, startedAt, Date.now()) ? OUTCOME_POLL_MS : false,
    retry: 1,
  })
}
