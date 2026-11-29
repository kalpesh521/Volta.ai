import { hasBattery, hasGrid, type SystemKind } from '@/features/energy/systemView'

/**
 * Starter questions, chosen per system type so a home is never offered a question about something it does not have
 * (no grid imports or bill savings for an off-grid home, no battery questions for a home without one). Every prompt is
 * one the assistant can answer from the home's own data.
 */
const GENERAL = {
  normal: 'Is my system performing normally?',
  appliances: 'Which appliances use the most energy?',
  washer: 'Best time to run the washing machine today?',
} as const

const BATTERY = {
  tonight: 'Will my battery last tonight?',
  full: 'When will my battery be full?',
} as const

const GRID = {
  savings: 'How much did I save this week?',
  imports: 'How much did I import from the grid today?',
} as const

const BY_KIND: Record<SystemKind, readonly string[]> = {
  off_grid: [BATTERY.tonight, BATTERY.full, GENERAL.appliances, GENERAL.washer, GENERAL.normal],
  hybrid: [BATTERY.tonight, GRID.savings, GENERAL.washer, GENERAL.normal, BATTERY.full, GENERAL.appliances],
  on_grid: [GRID.savings, GENERAL.washer, GRID.imports, GENERAL.normal, GENERAL.appliances],
}

/** While the profile is loading (or unknown) only questions that hold for every system type. */
const UNKNOWN: readonly string[] = [GENERAL.normal, GENERAL.appliances, GENERAL.washer]

/** Ordered most useful first; `limit` keeps the chip row short. */
export function suggestedPrompts(kind: SystemKind | null, limit = 4): string[] {
  return (kind ? BY_KIND[kind] : UNKNOWN).slice(0, limit)
}

/** Every prompt that could be offered to any home, for tests. */
export const ALL_PROMPTS = [...Object.values(GENERAL), ...Object.values(BATTERY), ...Object.values(GRID)]

/** True when a question presumes a grid connection / tariff (imports, exports, bill savings). */
export const presumesGrid = (prompt: string) => /grid|import|export|save|saving|bill|tariff/i.test(prompt)
/** True when a question presumes a battery. */
export const presumesBattery = (prompt: string) => /battery/i.test(prompt)

export const promptFits = (prompt: string, kind: SystemKind | null) =>
  (!presumesGrid(prompt) || hasGrid(kind)) && (!presumesBattery(prompt) || hasBattery(kind))
