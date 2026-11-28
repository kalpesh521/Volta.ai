import type { QueryClient } from '@tanstack/react-query'
import { authApi } from '@/api/endpoints/auth'
import { configureSession } from '@/api/http'
import type { AppStore } from '@/app/store'
import { logout, sessionEnded, tokenReceived } from './authSlice'

const CHANNEL = 'volta-auth'
const LOCK = 'volta-refresh'

type Message = { type: 'logout' } | { type: 'token'; token: string }

let inflight: Promise<string | null> | null = null

const withRefreshLock = <T>(task: () => Promise<T>): Promise<T> =>
  typeof navigator !== 'undefined' && navigator.locks ? navigator.locks.request(LOCK, task) : task()

export function installSession(store: AppStore, queryClient: QueryClient) {
  const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(CHANNEL)

  const endSession = () => {
    store.dispatch(sessionEnded())
    queryClient.clear()
  }

  const refreshAccessToken = () => {
    inflight ??= withRefreshLock(async () => {
      try {
        const { access_token } = await authApi.refresh()
        store.dispatch(tokenReceived(access_token))
        channel?.postMessage({ type: 'token', token: access_token } satisfies Message)
        return access_token
      } catch {
        return null
      }
    }).finally(() => {
      inflight = null
    })
    return inflight
  }

  configureSession({
    getAccessToken: () => store.getState().auth.accessToken,
    refreshAccessToken,
    onSessionExpired: endSession,
  })

  channel?.addEventListener('message', (event: MessageEvent<Message>) => {
    if (event.data.type === 'logout') endSession()
    if (event.data.type === 'token' && store.getState().auth.status === 'authenticated')
      store.dispatch(tokenReceived(event.data.token))
  })

  return {
    signOut: async () => {
      await store.dispatch(logout())
      queryClient.clear()
      channel?.postMessage({ type: 'logout' } satisfies Message)
    },
  }
}
