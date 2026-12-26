import type { SocketStatus } from './liveSocket'
import { isDemoSource } from './reported'

/**
 * How old the newest reading may be and still be called "Live". Readings arrive every ~1–5 s, so 30 s is several
 * missed ticks: enough to ride out a reconnect or a slow batch, short enough that "Live" is never a stretch.
 */
export const LIVE_MAX_AGE_MS = 30_000

/** Beyond this the data is too old to act on and the badge says "Offline" (the socket closing says so at once). */
export const OFFLINE_AFTER_MS = 15 * 60_000

/**
 * A connected inverter is fresh for at least this long, and this long exactly when its poll interval is unknown (a
 * webhook pushes when it likes). Matches the backend's `max(base, 2 x CONNECTOR_STALE_AFTER_SECONDS)` = 1 h, so the
 * screen never calls stale what alerts, rules and Suryaa still treat as current.
 */
export const CONNECTOR_FRESH_FALLBACK_MS = 60 * 60_000

/**
 * How long the newest reading counts as current: the one answer every "is it stale?" check uses. The simulator ticks
 * every few seconds, so demo data keeps the caller's short limit (`demoMs`). A real inverter is polled every 5–15 min
 * (or pushes on its own schedule), so it is fresh for two poll intervals and never less than an hour.
 */
export function freshForMs(
  source: string | null | undefined,
  pollIntervalS: number | null | undefined,
  demoMs: number = LIVE_MAX_AGE_MS,
): number {
  if (isDemoSource(source)) return demoMs
  const twoPolls = pollIntervalS && pollIntervalS > 0 ? 2 * pollIntervalS * 1000 : 0
  return Math.max(twoPolls, CONNECTOR_FRESH_FALLBACK_MS)
}

export type FreshnessState = 'waiting' | 'live' | 'stale' | 'offline'

export type Freshness = {
  state: FreshnessState
  /** Short visible text: "Live", "Data 2 min old", "Offline · last data 09:14". */
  label: string
  /** Precise wording for the tooltip and screen readers: "Live, updated 4 seconds ago". */
  description: string
  /** When the label next changes on its own (ms from now), or null if only new data / a socket change can change it. */
  nextChangeInMs: number | null
}

type Input = {
  /** Epoch ms of the newest reading, from `readingTime` (the reading's own timestamp, never its receipt time). */
  lastDataAt: number | null
  now: number
  socketStatus: SocketStatus
  /** Home's IANA zone, for "last data 09:14". */
  timeZone: string
  /** The reading's `data_source`; demo data when absent. */
  source?: string | null
  /** The inverter connection's poll interval (GET /energy/me/connection); null for a webhook or unknown. */
  pollIntervalS?: number | null
}

/**
 * When the newest reading was taken, as epoch ms, or null when there is none.
 *
 * Freshness must come from the reading itself: the server replays the last stored tick on every (re)connect and an
 * HTTP poll returns the same old tick, so the time a message *arrived* says nothing about how current the data is.
 * A timestamp ahead of the moment we received it (an accelerated simulator, a logger with a fast clock) is capped at
 * the receipt time, so it ages normally instead of looking live forever.
 */
export function readingTime(timestamp: string | null | undefined, receivedAt: number | null | undefined): number | null {
  if (!timestamp) return null
  const at = Date.parse(timestamp)
  if (Number.isNaN(at)) return null
  return receivedAt && receivedAt > 0 ? Math.min(at, receivedAt) : at
}

const plural = (n: number, unit: string) => `${n} ${unit}${n === 1 ? '' : 's'}`

/** "4 seconds", "2 minutes", "3 hours". */
export function ageInWords(ms: number) {
  const seconds = Math.floor(Math.max(0, ms) / 1000)
  if (seconds < 60) return plural(seconds, 'second')
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return plural(minutes, 'minute')
  return plural(Math.floor(minutes / 60), 'hour')
}

/** "1 min", "14 min", "2 h" — never seconds (under a minute old but past "Live" still reads "1 min"). */
function shortAge(ms: number) {
  const minutes = Math.max(1, Math.floor(ms / 60_000))
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h`
}

/** "09:14" for today in the home's zone, "28 Nov, 09:14" for an earlier day. */
export function clockLabel(at: number, now: number, timeZone: string) {
  const zone = safeZone(timeZone)
  const time = new Intl.DateTimeFormat('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: zone,
  })
  const day = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: zone })
  const sameDay = day.format(at) === day.format(now)
  return sameDay ? time.format(at) : `${day.format(at)}, ${time.format(at)}`
}

function safeZone(timeZone: string) {
  try {
    new Intl.DateTimeFormat('en-IN', { timeZone })
    return timeZone
  } catch {
    return undefined
  }
}

export function freshness({
  lastDataAt,
  now,
  socketStatus,
  timeZone,
  source,
  pollIntervalS,
}: Input): Freshness {
  const demo = isDemoSource(source)
  const liveMaxAge = freshForMs(source, pollIntervalS)
  // A polled inverter is only "offline" well past its window; the simulator keeps the 15-minute limit.
  const offlineAfter = demo ? OFFLINE_AFTER_MS : Math.max(OFFLINE_AFTER_MS, 2 * liveMaxAge)

  if (lastDataAt === null) {
    return socketStatus === 'offline'
      ? {
          state: 'offline',
          label: 'Offline',
          description: 'Offline, no data received yet',
          nextChangeInMs: null,
        }
      : {
          state: 'waiting',
          label: 'Connecting…',
          description: 'Waiting for the first reading',
          nextChangeInMs: null,
        }
  }

  // Clamp: the receipt clock and the reading clock can disagree by a second or so.
  const age = Math.max(0, now - lastDataAt)
  const clock = clockLabel(lastDataAt, now, timeZone)

  if (socketStatus === 'offline' || age > offlineAfter) {
    return {
      state: 'offline',
      label: `Offline · last data ${clock}`,
      description: `Offline, showing the last data from ${clock} (${ageInWords(age)} ago)`,
      nextChangeInMs: null,
    }
  }

  if (!demo && age <= liveMaxAge) {
    // Within the inverter's own reporting rhythm: current, so the age is said plainly, never as a warning.
    const minutes = Math.floor(age / 60_000)
    const nextMinute = (minutes + 1) * 60_000 - age
    return {
      state: 'live',
      label: minutes < 1 ? 'Updated just now' : `Updated ${shortAge(age)} ago`,
      description: `Updated ${ageInWords(age)} ago, last reading at ${clock}`,
      nextChangeInMs: Math.min(
        minutes < 60 ? nextMinute : 3_600_000 - (age % 3_600_000),
        liveMaxAge - age + 1,
      ),
    }
  }

  if (age <= liveMaxAge) {
    return {
      state: 'live',
      label: 'Live',
      description: `Live, updated ${ageInWords(age)} ago`,
      nextChangeInMs: liveMaxAge - age + 1,
    }
  }

  const minutes = Math.floor(age / 60_000)
  const nextLabelAt = minutes < 60 ? (minutes + 1) * 60_000 : (Math.floor(minutes / 60) + 1) * 3_600_000
  return {
    state: 'stale',
    label: `Data ${shortAge(age)} old`,
    description: `Data is ${ageInWords(age)} old, last reading at ${clock}`,
    nextChangeInMs: Math.min(nextLabelAt, offlineAfter + 1) - age,
  }
}
