import type { Condition, Rule } from '@/api/endpoints/automations'

export type RuleDraft = {
  name: string
  socAbove: number
  requireSun: boolean
  sunKw: number
  device: string
  action: 'turn_on' | 'turn_off'
  durationMinutes: number
  maxPerDay: number
  window: { start: string; end: string } | null
}

export const DEFAULT_DRAFT: RuleDraft = {
  name: 'Solar surplus geyser',
  socAbove: 80,
  requireSun: true,
  sunKw: 2,
  device: '',
  action: 'turn_on',
  durationMinutes: 30,
  maxPerDay: 1,
  window: null,
}

const slug = (value: string) =>
  value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40) || 'rule'

export function buildRule(draft: RuleDraft, suffix = Date.now().toString(36)): Rule {
  const conditions: Condition[] = [
    { kind: 'compare', metric: 'battery.soc_percent', op: '>', value: draft.socAbove },
  ]
  if (draft.requireSun)
    conditions.push({ kind: 'compare', metric: 'solar.power_kw', op: '>=', value: draft.sunKw })
  return {
    dsl_version: '1.0',
    id: `${slug(draft.name)}-${suffix}`.slice(0, 64),
    name: draft.name.trim().slice(0, 80) || 'My rule',
    enabled: true,
    timezone: 'Asia/Kolkata',
    trigger: conditions.length === 1 ? conditions[0]! : { kind: 'all', conditions },
    for_seconds: 300,
    cooldown_seconds: 3600,
    max_fires_per_day: draft.maxPerDay,
    ...(draft.window ? { schedule: { windows: [draft.window] } } : {}),
    actions: [
      {
        kind: 'propose_device_action',
        action: draft.action,
        device: draft.device,
        ...(draft.action === 'turn_on' ? { duration_minutes: draft.durationMinutes } : {}),
      },
    ],
  }
}

export function describeDraft(draft: RuleDraft, deviceName: string) {
  const when = `When the battery is above ${draft.socAbove}%`
  const sun = draft.requireSun ? ` and solar is at least ${draft.sunKw} kW` : ''
  const then =
    draft.action === 'turn_on'
      ? `, turn on the ${deviceName.toLowerCase()} for ${draft.durationMinutes} minutes`
      : `, turn off the ${deviceName.toLowerCase()}`
  return `${when}${sun}${then}. At most ${draft.maxPerDay} time${draft.maxPerDay === 1 ? '' : 's'} a day.`
}

const SENTENCE = /battery\s+(?:is\s+)?(?:above|over|>)\s*(\d{1,3})\s*%/i
const DURATION = /(\d{1,3})\s*(?:min|minutes)/i

export function parseSentence(
  sentence: string,
  draft: RuleDraft,
  devices: readonly { id: string; name: string }[],
): RuleDraft {
  const next = { ...draft }
  const soc = sentence.match(SENTENCE)
  if (soc) next.socAbove = Math.min(100, Number(soc[1]))
  const duration = sentence.match(DURATION)
  if (duration) next.durationMinutes = Number(duration[1])
  next.requireSun = /sunny|sun\b|solar/i.test(sentence)
  next.action = /turn\s+off|switch\s+off|stop/i.test(sentence) ? 'turn_off' : 'turn_on'
  const lower = sentence.toLowerCase()
  const match =
    devices.find((d) => lower.includes(d.name.toLowerCase()) || lower.includes(d.id.replaceAll('_', ' '))) ??
    devices.find(
      (d) =>
        (/geyser|heater/.test(lower) && /heater|geyser/i.test(d.name + d.id)) ||
        (/\bev\b|car/.test(lower) && /ev|car/i.test(d.name + d.id)) ||
        (/wash/.test(lower) && /wash/i.test(d.name + d.id)) ||
        (/pump/.test(lower) && /pump/i.test(d.name + d.id)),
    )
  if (match) next.device = match.id
  return next
}
