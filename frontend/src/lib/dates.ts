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
