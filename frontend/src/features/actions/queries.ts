import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { assistantApi, type ActionProposal } from '@/api/endpoints/assistant'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'
import { OUTCOME_POLL_MS, shouldPollOutcome } from './confirmation'

/**
 * A proposal made by an outside assistant expires about two minutes after it is made, so the pending list is
 * re-read every few seconds while the tab is visible (TanStack pauses interval refetches in a hidden tab).
 */
export const PENDING_POLL_MS = 5_000
export const PENDING_LIMIT = 20
export const RECENT_LIMIT = 20
/** While a recent action is still on its way to the device, re-read the history so its outcome shows up. */
const RECENT_POLL_MS = 3_000

/** The home's actions that can still be confirmed, newest first, whatever created them (chat or MCP). */
export function usePendingActions(householdId: string | null) {
  return useQuery({
    queryKey: qk.actions.pending(householdId),
    queryFn: () =>
      assistantApi.listActions({ status: 'awaiting_confirmation', limit: PENDING_LIMIT, householdId }),
    staleTime: 2_000,
    refetchInterval: PENDING_POLL_MS,
    refetchOnWindowFocus: true,
  })
}

/** The active home's pending actions: the top bar, Overview and the actions page share this cache entry. */
export function useActivePendingActions() {
  return usePendingActions(useHousehold())
}

/** The last actions of any status, for the history list. */
export function useRecentActions(householdId: string | null) {
  return useQuery({
    queryKey: qk.actions.recent(householdId),
    queryFn: () => assistantApi.listActions({ limit: RECENT_LIMIT, householdId }),
    refetchOnWindowFocus: true,
    refetchInterval: (query) => (query.state.data?.some((a) => a.status === 'queued') ? RECENT_POLL_MS : false),
  })
}

/** Re-read every action list and the notifications (a decision clears the "waiting for confirmation" alert). */
export function useInvalidateActions() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.actions.all }),
      queryClient.invalidateQueries({ queryKey: qk.notificationsAll }),
    ])
}

/**
 * Confirm or reject a device action. The proposal's own home is sent (falling back to the active home) so a
 * proposal made for one home is never resolved against another.
 */
export function useActionDecision(proposal: Pick<ActionProposal, 'proposal_id'>, proposalHouseholdId?: string | null) {
  const activeHouseholdId = useHousehold()
  const householdId = proposalHouseholdId ?? activeHouseholdId
  const invalidate = useInvalidateActions()
  return useMutation({
    mutationFn: (confirmed: boolean) =>
      confirmed
        ? assistantApi.confirmAction(proposal.proposal_id, true, householdId)
        : assistantApi.rejectAction(proposal.proposal_id, householdId),
    // Also on error: a 409 means it expired or was decided elsewhere, so the lists are out of date either way.
    onSettled: () => void invalidate(),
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
    queryKey: qk.actions.detail(proposal.proposal_id, householdId),
    queryFn: () => assistantApi.getAction(proposal.proposal_id, householdId),
    enabled: proposal.status === 'queued',
    refetchInterval: (query) =>
      shouldPollOutcome(query.state.data?.status ?? proposal.status, startedAt, Date.now()) ? OUTCOME_POLL_MS : false,
    retry: 1,
  })
}
