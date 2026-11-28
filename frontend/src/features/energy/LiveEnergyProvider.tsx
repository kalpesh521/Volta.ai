import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, type ReactNode } from 'react'
import { useStore } from 'react-redux'
import { refreshAccessToken } from '@/api/http'
import type { RootState } from '@/app/store'
import { useHousehold } from '@/features/household/useHousehold'
import { LiveSocket } from './liveSocket'
import { LiveSocketContext } from './liveSocketContext'

export function LiveEnergyProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const store = useStore<RootState>()
  const householdId = useHousehold()
  const socket = useMemo(
    () =>
      new LiveSocket({
        householdId,
        queryClient,
        getToken: () => store.getState().auth.accessToken,
        refreshToken: refreshAccessToken,
      }),
    [householdId, queryClient, store],
  )

  useEffect(() => {
    socket.start()
    return () => socket.stop()
  }, [socket])

  return <LiveSocketContext value={socket}>{children}</LiveSocketContext>
}
