import type { FieldQuality, LiveEnergy } from '@/api/endpoints/energy'

/**
 * Real inverters do not report every value (many hide battery level or health). The live payload then carries
 * `null`, which must never be shown or computed as 0: show a dash and this note instead.
 */
export const NOT_REPORTED = 'Not reported by your inverter'
export const NOT_REPORTED_DASH = '—'

/** A finite number the inverter actually sent (null, undefined and NaN are "not reported"). */
export const isReported = (value: number | null | undefined): value is number =>
  typeof value === 'number' && Number.isFinite(value)

/** "62%" for a reported percentage, "—" otherwise. */
export const percentOrDash = (value: number | null | undefined) =>
  isReported(value) ? `${Math.round(value)}%` : NOT_REPORTED_DASH

/** The quality of one dotted field ("battery.soc_percent"); a null value always counts as missing. */
export function fieldQuality(
  live: Pick<LiveEnergy, 'field_quality'> | null | undefined,
  path: string,
  value?: number | null,
): FieldQuality | null {
  if (value === null) return 'missing'
  return live?.field_quality?.[path] ?? null
}

/**
 * Data sources whose readings are modelled, not measured (the simulator's demo data and its test aliases), as opposed
 * to a connected inverter.
 */
export const MODELLED_SOURCES: ReadonlySet<string> = new Set(['simulator', 'synthetic', 'demo', 'test'])

/** Demo data: a modelled source, or no source named at all (older payloads). */
export const isDemoSource = (source: string | null | undefined) =>
  !source || MODELLED_SOURCES.has(source.toLowerCase())
