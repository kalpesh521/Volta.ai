import type { SocketStatus } from './liveSocket'

/**
 * How old the newest reading may be and still be called "Live". Readings arrive every ~1–5 s, so 30 s is several
 * missed ticks: enough to ride out a reconnect or a slow batch, short enough that "Live" is never a stretch.
 */
export const LIVE_MAX_AGE_MS = 30_000

/** Beyond this the data is too old to act on and the badge says "Offline" (the socket closing says so at once). */
export const OFFLINE_AFTER_MS = 15 * 60_000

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

export function freshness({ lastDataAt, now, socketStatus, timeZone }: Input): Freshness {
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

  if (socketStatus === 'offline' || age > OFFLINE_AFTER_MS) {
    return {
      state: 'offline',
      label: `Offline · last data ${clock}`,
      description: `Offline, showing the last data from ${clock} (${ageInWords(age)} ago)`,
      nextChangeInMs: null,
    }
  }

  if (age <= LIVE_MAX_AGE_MS) {
    return {
      state: 'live',
      label: 'Live',
      description: `Live, updated ${ageInWords(age)} ago`,
      nextChangeInMs: LIVE_MAX_AGE_MS - age + 1,
    }
  }

  const minutes = Math.floor(age / 60_000)
  const nextLabelAt = minutes < 60 ? (minutes + 1) * 60_000 : (Math.floor(minutes / 60) + 1) * 3_600_000
  return {
    state: 'stale',
    label: `Data ${shortAge(age)} old`,
    description: `Data is ${ageInWords(age)} old, last reading at ${clock}`,
    nextChangeInMs: Math.min(nextLabelAt, OFFLINE_AFTER_MS + 1) - age,
  }
}
