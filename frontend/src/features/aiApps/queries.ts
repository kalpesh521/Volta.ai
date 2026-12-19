import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { mcpApi, type ConsentApproval, type DeveloperTokenRequest } from '@/api/endpoints/mcp'
import { qk } from '@/api/queryKeys'
import { ACTIVITY_LIMIT, shouldRetryConsent } from './view'

/** One pending sign-in request. It is read once: re-reading after a decision would only return 409. */
export function useConsentRequest(requestId: string | null) {
  return useQuery({
    queryKey: qk.mcp.consent(requestId ?? ''),
    queryFn: () => mcpApi.consentRequest(requestId!),
    enabled: !!requestId,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: shouldRetryConsent,
  })
}

export type ConsentChoice = { kind: 'approve'; body: ConsentApproval } | { kind: 'deny' }

export function useConsentDecision(requestId: string) {
  return useMutation({
    mutationFn: (choice: ConsentChoice) =>
      choice.kind === 'approve' ? mcpApi.approve(requestId, choice.body) : mcpApi.deny(requestId),
  })
}

/** The deployment's MCP address and sign-in method; it changes only with a redeploy. */
export function useMcpInfo() {
  return useQuery({ queryKey: qk.mcp.info, queryFn: mcpApi.info, staleTime: Infinity, retry: false })
}

export function useMcpConnections() {
  return useQuery({ queryKey: qk.mcp.connections, queryFn: mcpApi.connections, refetchOnWindowFocus: true })
}

/** Disconnect an app; connections and activity are re-read whatever the answer (a 404 means it is already gone). */
export function useDisconnectApp() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (grantId: string) => mcpApi.disconnect(grantId),
    onSettled: () => queryClient.invalidateQueries({ queryKey: qk.mcp.all }),
  })
}

/** The last calls made by connected apps, for one home or (null) all homes. */
export function useMcpActivity(householdId: string | null) {
  return useQuery({
    queryKey: qk.mcp.activity(householdId),
    queryFn: () => mcpApi.activity({ limit: ACTIVITY_LIMIT, householdId }),
    refetchOnWindowFocus: true,
  })
}

/** The minted token lives only in this mutation's result (never in the query cache), so it is shown once. */
export function useCreateDeveloperToken() {
  return useMutation({ mutationFn: (body: DeveloperTokenRequest) => mcpApi.createToken(body) })
}

export function useRevokeDeveloperToken() {
  return useMutation({ mutationFn: (token: string) => mcpApi.revokeToken(token) })
}
