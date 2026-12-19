import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  connectorsApi,
  type ConnectionRequest,
  type SavedConnection,
  type SolarConnection,
} from '@/api/endpoints/connectors'
import { qk } from '@/api/queryKeys'
import { useHousehold } from '@/features/household/useHousehold'

/** The connector catalogue; it only changes with a deploy. */
export function useConnectorProviders() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.connectors.providers(householdId),
    queryFn: () => connectorsApi.providers(householdId),
    staleTime: 30 * 60_000,
  })
}

/** The active home's inverter connection (provider "simulator" + "not_connected" = demo data). */
export function useSolarConnection(enabled = true) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: qk.energy.connection(householdId),
    queryFn: () => connectorsApi.connection(householdId),
    enabled,
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  })
}

/**
 * Test / save / disconnect. Credentials travel only in the mutation's request body; the page resets these mutations
 * after use so they do not linger in the mutation cache. Save and disconnect refresh the connection and the live
 * reading (its `data_source` changes).
 */
export function useConnectionMutations() {
  const queryClient = useQueryClient()
  const householdId = useHousehold()
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.energy.connection(householdId) }),
      queryClient.invalidateQueries({ queryKey: qk.energy.live(householdId) }),
    ])
  return {
    test: useMutation({ mutationFn: (body: ConnectionRequest) => connectorsApi.test(body, householdId) }),
    save: useMutation({
      mutationFn: (body: ConnectionRequest) => connectorsApi.save(body, householdId),
      onSuccess: (saved) => {
        // Cache the connection without the one-time webhook URL; the page keeps that in local state only.
        const connection: SolarConnection = { ...saved }
        delete (connection as SavedConnection).webhook_url
        queryClient.setQueryData(qk.energy.connection(householdId), connection)
        return refresh()
      },
    }),
    disconnect: useMutation({ mutationFn: () => connectorsApi.disconnect(householdId), onSettled: refresh }),
  }
}
