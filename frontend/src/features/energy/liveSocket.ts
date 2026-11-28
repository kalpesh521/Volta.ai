import type { QueryClient } from '@tanstack/react-query'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { qk } from '@/api/queryKeys'
import { socketUrl } from '@/api/ws'

export type SocketStatus = 'idle' | 'connecting' | 'live' | 'reconnecting' | 'offline'

type Snapshot = { status: SocketStatus; lastMessageAt: number | null }
type Options = {
  householdId: string | null
  getToken: () => string | null
  refreshToken: () => Promise<string | null>
  queryClient: QueryClient
}

const MAX_BACKOFF = 30_000

export class LiveSocket {
  private socket: WebSocket | null = null
  private retry = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private closed = false
  private snapshot: Snapshot = { status: 'idle', lastMessageAt: null }
  private readonly listeners = new Set<() => void>()

  constructor(private readonly options: Options) {}

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  getSnapshot = () => this.snapshot

  start() {
    this.closed = false
    this.connect()
  }

  stop() {
    this.closed = true
    if (this.timer) clearTimeout(this.timer)
    this.socket?.close(1000)
    this.socket = null
    this.set({ status: 'idle' })
  }

  private set(next: Partial<Snapshot>) {
    this.snapshot = { ...this.snapshot, ...next }
    this.listeners.forEach((listener) => listener())
  }

  private connect() {
    const token = this.options.getToken()
    if (!token || this.closed) return
    this.set({ status: this.retry ? 'reconnecting' : 'connecting' })
    const socket = new WebSocket(
      socketUrl('/ws/energy', { token, household_id: this.options.householdId ?? undefined }),
    )
    this.socket = socket

    socket.onmessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as { type: string; live?: LiveEnergy }
      if (message.type === 'telemetry' && message.live) {
        this.retry = 0
        this.options.queryClient.setQueryData(qk.energy.live(this.options.householdId), message.live)
        this.set({ status: 'live', lastMessageAt: Date.now() })
      }
    }

    socket.onclose = async (event) => {
      if (this.closed || this.socket !== socket) return
      if (event.code === 4401) {
        const refreshed = await this.options.refreshToken()
        if (!refreshed) return this.set({ status: 'offline' })
      }
      if (event.code === 4403 || event.code === 1008) return this.set({ status: 'offline' })
      this.scheduleReconnect()
    }
  }

  private scheduleReconnect() {
    this.retry += 1
    this.set({ status: 'reconnecting' })
    const delay = Math.min(MAX_BACKOFF, 1000 * 2 ** Math.min(this.retry, 5)) * (0.75 + Math.random() * 0.5)
    this.timer = setTimeout(() => this.connect(), delay)
  }
}
