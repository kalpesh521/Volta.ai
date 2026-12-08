import type { BuilderDevice, RuleDraft, TimeWindow, TriggerKind } from './ruleBuilder'

/**
 * Turn a plain sentence into a rule draft, in the browser.
 *
 * The server's rule writer needs the language model, so the guided builder parses locally with fixed rules and the user
 * checks every field on the next step. Matching is by whole words ("car" never matches "careful"), devices come from the
 * home's own list, and anything the sentence does not mention keeps the value it had.
 */

export type ParseResult = {
  draft: RuleDraft
  /** Which fields the sentence set, so the form can say what it understood. */
  understood: (keyof RuleDraft)[]
}

/** Everyday words for a device type. A device also matches its own name and type words. */
const SYNONYMS: Record<string, string[]> = {
  water_heater: ['geyser', 'water heater', 'heater', 'boiler'],
  ev_charger: ['ev', 'car', 'electric car', 'ev charger', 'charger', 'scooter'],
  washing_machine: ['washing machine', 'washer', 'laundry'],
  dishwasher: ['dishwasher', 'dish washer'],
  pump: ['pump', 'water pump', 'motor', 'borewell'],
  water_pump: ['pump', 'water pump', 'motor', 'borewell'],
  air_conditioner: ['ac', 'a/c', 'air conditioner', 'aircon'],
  ac: ['ac', 'a/c', 'air conditioner', 'aircon'],
  refrigerator: ['fridge', 'refrigerator'],
  fridge: ['fridge', 'refrigerator'],
  iron: ['iron'],
  microwave: ['microwave', 'oven'],
  oven: ['oven'],
}

const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&')

/** Whole-word, whole-phrase match: "car" is in "charge the car" but not in "be careful". */
export const hasPhrase = (text: string, phrase: string) =>
  phrase.trim() !== '' && new RegExp(`(?<![a-z0-9])${escape(phrase.toLowerCase().trim())}(?![a-z0-9])`).test(text)

const normalise = (sentence: string) =>
  sentence
    .toLowerCase()
    .replace(/[’‘]/g, "'")
    .replace(/\s+/g, ' ')
    .trim()

function devicePhrases(device: BuilderDevice): string[] {
  const type = device.type.toLowerCase()
  return [
    device.name.toLowerCase(),
    type.replaceAll('_', ' '),
    device.id.toLowerCase().replace(/^dev_/, '').replaceAll('_', ' '),
    ...(SYNONYMS[type] ?? []),
  ]
}

/** The home's device the sentence names, preferring the longest matching phrase (so "water pump" beats "water heater"'s "water"). */
export function matchDevice(sentence: string, devices: readonly BuilderDevice[]): BuilderDevice | undefined {
  const text = normalise(sentence)
  let best: { device: BuilderDevice; length: number } | undefined
  for (const device of devices) {
    for (const phrase of devicePhrases(device)) {
      if (hasPhrase(text, phrase) && (!best || phrase.length > best.length)) best = { device, length: phrase.length }
    }
  }
  return best?.device
}

// --- on / off -----------------------------------------------------------------------------------------

const OFF = /\b(?:turn|switch|shut|power)\s+(?:(?:the|my|it|off)\s+)?(?:[a-z/]+\s+){0,2}?off\b|\b(?:turn|switch|shut)\s+off\b|\bstop\s+(?:the|my)\b/
const ON = /\b(?:turn|switch|power)\s+(?:(?:the|my|it)\s+)?(?:[a-z/]+\s+){0,2}?on\b|\b(?:run|start|charge|heat)\b/

export function parseAction(sentence: string): RuleDraft['action'] | null {
  const text = normalise(sentence)
  if (OFF.test(text)) return 'turn_off'
  if (ON.test(text)) return 'turn_on'
  return null
}

// --- battery and surplus ----------------------------------------------------------------------------

const BELOW = /\bbattery\b[^.%\d]{0,30}?\b(?:below|under|less than|lower than|drops? (?:below|under|to)|falls? (?:below|under|to)|<|at or below)\s*(\d{1,3})\s*%?/
const ABOVE = /\bbattery\b[^.%\d]{0,30}?\b(?:above|over|more than|higher than|greater than|>|at least|reaches|hits)\s*(\d{1,3})\s*%?/
const FULL = /\bbattery\b[^.]{0,20}\b(?:is |gets )?full\b/
const SURPLUS = /\b(?:sunny|sunshine|surplus|excess|spare|extra|free)\b|\b(?:on|from|with) solar\b|\bsun is (?:out|shining|strong)\b/

const clampPercent = (value: number) => Math.min(100, Math.max(0, value))

type TriggerParse = { trigger: TriggerKind; threshold?: number; floor?: number }

export function parseTrigger(sentence: string): TriggerParse | null {
  const text = normalise(sentence)
  const below = text.match(BELOW)
  if (below) return { trigger: 'battery_below', threshold: clampPercent(Number(below[1])) }
  const above = text.match(ABOVE)
  const aboveValue = above ? clampPercent(Number(above[1])) : FULL.test(text) ? 95 : null
  const surplus = SURPLUS.test(text)
  // "battery above 85% and it's sunny": spare solar, keeping the battery at or above 85%.
  if (surplus) return aboveValue !== null ? { trigger: 'surplus', floor: aboveValue } : { trigger: 'surplus' }
  if (aboveValue !== null) return { trigger: 'battery_above', threshold: aboveValue }
  return null
}

// --- time ---------------------------------------------------------------------------------------------

const TIME = String.raw`(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?|(noon|midday|midnight)`

/** `bare`: a plain hour like "2" (no minutes, no leading zero, no am/pm), the only form whose half of day is guessed. */
type ClockTime = { hour: number; minute: number; meridiem: boolean; bare: boolean }

function readTime(match: RegExpMatchArray, offset: number): ClockTime | null {
  const word = match[offset + 3]
  if (word) return { hour: word === 'midnight' ? 0 : 12, minute: 0, meridiem: true, bare: false }
  let hour = Number(match[offset])
  const minute = Number(match[offset + 1] ?? 0)
  const meridiem = match[offset + 2]?.replaceAll('.', '')
  if (hour > 23 || minute > 59) return null
  if (meridiem) {
    if (hour < 1 || hour > 12) return null
    hour = (hour % 12) + (meridiem === 'pm' ? 12 : 0)
  }
  const bare = !meridiem && match[offset + 1] === undefined && !match[offset]!.startsWith('0')
  return { hour, minute, meridiem: !!meridiem, bare }
}

/** A bare 1–6 reads as afternoon or evening ("after 3" is 15:00): rules here are about daytime solar. */
const daytime = (time: ClockTime) => (time.bare && time.hour >= 1 && time.hour <= 6 ? time.hour + 12 : time.hour)

const hhmm = (hour: number, minute: number) => `${String(hour % 24).padStart(2, '0')}:${String(minute).padStart(2, '0')}`

export function parseWindow(sentence: string): TimeWindow | null {
  const text = normalise(sentence)
  const between = text.match(new RegExp(String.raw`\b(?:between|from)\s+(?:${TIME})\s+(?:and|to|till|until|-)\s+(?:${TIME})`))
  if (between) {
    const start = readTime(between, 1)
    const end = readTime(between, 5)
    if (!start || !end) return null
    const startHour = daytime(start)
    let endHour = daytime(end)
    if (end.bare && endHour <= startHour && endHour + 12 < 24 && endHour + 12 > startHour) endHour += 12
    const window = { start: hhmm(startHour, start.minute), end: hhmm(endHour, end.minute) }
    return window.start === window.end ? null : window
  }
  const after = text.match(new RegExp(String.raw`\b(?:after|from)\s+(?:${TIME})`))
  if (after) {
    const time = readTime(after, 1)
    if (!time) return null
    const start = hhmm(daytime(time), time.minute)
    return start === '00:00' ? null : { start, end: '00:00' }
  }
  const before = text.match(new RegExp(String.raw`\b(?:before|until|till)\s+(?:${TIME})`))
  if (before) {
    const time = readTime(before, 1)
    if (!time) return null
    const end = hhmm(daytime(time), time.minute)
    return end === '00:00' ? null : { start: '00:00', end }
  }
  return null
}

// --- duration and repetition --------------------------------------------------------------------------

export function parseDuration(sentence: string): number | null {
  const text = normalise(sentence)
  const minutes = text.match(/\bfor\s+(\d{1,4})\s*(?:min|mins|minute|minutes)\b/)
  if (minutes) return Number(minutes[1])
  const hours = text.match(/\bfor\s+(\d{1,2}(?:\.\d)?|an|one|two|three|half an)\s*(?:hr|hrs|hour|hours)\b/)
  if (!hours) return null
  const word: Record<string, number> = { an: 1, one: 1, two: 2, three: 3, 'half an': 0.5 }
  return Math.round((word[hours[1]!] ?? Number(hours[1])) * 60)
}

export function parseMaxPerDay(sentence: string): number | null {
  const text = normalise(sentence)
  if (/\bonce\b/.test(text)) return 1
  if (/\btwice\b/.test(text)) return 2
  const times = text.match(/\b(\d{1,2})\s+times\s+(?:a|per)\s+day\b/)
  return times ? Number(times[1]) : null
}

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

export const DURATION_RANGE = { min: 5, max: 240 } as const
export const MAX_PER_DAY_RANGE = { min: 1, max: 6 } as const

// --- all together ---------------------------------------------------------------------------------------

/**
 * Apply what the sentence says to `draft`. `batteryTriggers` false (a home without a battery) turns a battery condition into
 * a spare-solar one, because the server would refuse a battery reading such a home does not have.
 */
export function parseSentence(
  sentence: string,
  draft: RuleDraft,
  devices: readonly BuilderDevice[],
  { batteryTriggers = true }: { batteryTriggers?: boolean } = {},
): ParseResult {
  const next: RuleDraft = { ...draft }
  const understood: (keyof RuleDraft)[] = []
  const set = <K extends keyof RuleDraft>(key: K, value: RuleDraft[K]) => {
    next[key] = value
    understood.push(key)
  }

  const device = matchDevice(sentence, devices)
  if (device) set('device', device.id)
  const action = parseAction(sentence)
  if (action) set('action', action)

  const trigger = parseTrigger(sentence)
  if (trigger) {
    if (trigger.trigger !== 'surplus' && !batteryTriggers) {
      set('trigger', 'surplus')
    } else {
      set('trigger', trigger.trigger)
      if (trigger.threshold !== undefined) set('socThreshold', trigger.threshold)
      if (trigger.floor !== undefined) set('socFloor', trigger.floor)
    }
  }

  const window = parseWindow(sentence)
  if (window) set('window', window)
  const duration = parseDuration(sentence)
  if (duration !== null) set('durationMinutes', clamp(duration, DURATION_RANGE.min, DURATION_RANGE.max))
  const perDay = parseMaxPerDay(sentence)
  if (perDay !== null) set('maxPerDay', clamp(perDay, MAX_PER_DAY_RANGE.min, MAX_PER_DAY_RANGE.max))

  return { draft: next, understood }
}
