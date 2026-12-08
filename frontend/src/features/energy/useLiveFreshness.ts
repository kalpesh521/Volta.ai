import { useEffect, useState } from 'react'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { freshness, readingTime, type Freshness } from './freshness'
import { useLiveSocketStatus } from './liveSocketContext'
import { useHomeTimeZone, useLiveEnergy } from './queries'

const selectTimestamp = (live: LiveEnergy) => live.timestamp

export type LiveFreshness = Freshness & {
  /** Epoch ms of the newest reading, or null. */
  lastDataAt: number | null
  /** Recompute the age now (hover / focus), for an exact tooltip. */
  refresh: () => void
}

/**
 * The one freshness answer for the live data, shared by the top-bar badge, the Overview health badge and the Live
 * Flow banner, so no screen calls data "live" that another calls old. Re-renders only when the wording changes or a
 * new reading arrives — never on a per-second tick.
 */
export function useLiveFreshness(): LiveFreshness {
  const { data: timestamp, dataUpdatedAt } = useLiveEnergy(selectTimestamp)
  const socket = useLiveSocketStatus()
  const timeZone = useHomeTimeZone()
  const [now, setNow] = useState(() => Date.now())
  const lastDataAt = readingTime(timestamp, dataUpdatedAt)
  const info = freshness({ lastDataAt, now, socketStatus: socket.status, timeZone })
  const delay = info.nextChangeInMs

  useEffect(() => {
    if (delay === null) return
    const id = setTimeout(() => setNow(Date.now()), delay)
    return () => clearTimeout(id)
  }, [delay, lastDataAt])

  return { ...info, lastDataAt, refresh: () => setNow(Date.now()) }
}
