import { createContext, use, useSyncExternalStore } from 'react'
import type { LiveSocket, SocketStatus } from './liveSocket'

export const LiveSocketContext = createContext<LiveSocket | null>(null)

const IDLE = { status: 'idle' as SocketStatus, lastMessageAt: null }
const noop = () => () => undefined

export function useLiveSocketStatus() {
  const socket = use(LiveSocketContext)
  return useSyncExternalStore(socket?.subscribe ?? noop, socket?.getSnapshot ?? (() => IDLE))
}
