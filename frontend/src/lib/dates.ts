/**
 * Server timestamps are UTC, but some come back without a zone (SQLite, older rows).
 * `Date.parse` would read those as local time, so mark them as UTC first.
 */
export function asUtc(iso: string): string {
  return /(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`
}

/** Epoch milliseconds of a server timestamp (zone-less values read as UTC); NaN when unparseable. */
export const parseServerTime = (iso: string): number => Date.parse(asUtc(iso))

export const isoDate = (date: Date) => {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export const lastNDays = (n: number, from = new Date()) =>
  Array.from({ length: n }, (_, i) => {
    const date = new Date(from)
    date.setDate(date.getDate() - (n - 1 - i))
    return isoDate(date)
  })

/** Calendar zone that defines a household's "day" when the API does not say otherwise. */
export const DEFAULT_HOME_TIMEZONE = 'Asia/Kolkata'

const zoneDateFormats = new Map<string, Intl.DateTimeFormat>()

/** YYYY-MM-DD of `date` on the wall calendar of `timeZone` (falls back to the browser zone if unknown). */
export function isoDateInZone(date: Date, timeZone: string) {
  let format = zoneDateFormats.get(timeZone)
  if (!format) {
    try {
      format = new Intl.DateTimeFormat('en-CA', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      })
    } catch {
      return isoDate(date)
    }
    zoneDateFormats.set(timeZone, format)
  }
  const parts = Object.fromEntries(format.formatToParts(date).map((part) => [part.type, part.value]))
  return `${parts.year}-${parts.month}-${parts.day}`
}

/** Shift a YYYY-MM-DD calendar date by whole days (pure calendar arithmetic, no zone). */
export function addDays(iso: string, days: number) {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(Date.UTC(y!, m! - 1, d! + days))
  return date.toISOString().slice(0, 10)
}

/** The last `n` calendar days ending today in `timeZone`, oldest first. */
export const lastNDaysInZone = (n: number, timeZone: string, now = new Date()) => {
  const today = isoDateInZone(now, timeZone)
  return Array.from({ length: n }, (_, i) => addDays(today, i - (n - 1)))
}

const calendarWeekday = new Intl.DateTimeFormat('en-IN', { weekday: 'short', timeZone: 'UTC' })
const calendarLong = new Intl.DateTimeFormat('en-IN', {
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
})
const calendarNoon = (iso: string) => new Date(`${iso}T12:00:00Z`)

/** "Mon" for a YYYY-MM-DD calendar date, independent of the browser zone. */
export const weekdayShort = (iso: string) => calendarWeekday.format(calendarNoon(iso))
/** "Mon, 23 Nov" for a YYYY-MM-DD calendar date, independent of the browser zone. */
export const calendarDayLabel = (iso: string) => calendarLong.format(calendarNoon(iso))

const timeFormat = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })
const dayFormat = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' })
const weekdayFormat = new Intl.DateTimeFormat('en-IN', { weekday: 'narrow' })

type DateInput = string | number | Date | null | undefined

const toDate = (value: DateInput) => {
  if (value === null || value === undefined || value === '') return null
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

const safeFormat = (format: Intl.DateTimeFormat, value: DateInput, fallback: string) => {
  const date = toDate(value)
  if (date) return format.format(date)
  return typeof value === 'string' && value.trim() ? value : fallback
}

export const formatTime = (value: DateInput, fallback = '—') => safeFormat(timeFormat, value, fallback)
export const formatDay = (value: DateInput, fallback = '—') => safeFormat(dayFormat, value, fallback)
export const weekdayInitial = (value: string) => {
  const date = toDate(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T12:00:00` : value)
  return date ? weekdayFormat.format(date) : value.slice(0, 1).toUpperCase()
}

export function relativeAge(fromMs: number, nowMs = Date.now()) {
  const seconds = Math.max(0, Math.round((nowMs - fromMs) / 1000))
  if (seconds < 60) return `${seconds} s ago`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  return `${Math.round(minutes / 60)} h ago`
}

export function greeting(now = new Date()) {
  const hour = now.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}
